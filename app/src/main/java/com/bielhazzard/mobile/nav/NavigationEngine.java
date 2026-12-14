package com.bielhazzard.mobile.nav;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.HashMap;
import java.util.Map;

/**
 * Safety-first route follower. The recorded route is immutable.
 * Temporary obstacles create a transient path to a later original waypoint.
 */
public final class NavigationEngine {
    public enum State { WAITING_FOR_LOCALIZATION, FOLLOWING_ROUTE, DETOUR, RECOVERING, ARRIVED, NO_PATH, STALLED, WAITING_FOR_STEP, RETURNING_TO_STAND }
    public static final double MIN_CONFIDENCE = 0.82;
    private static final long MAX_IDLE_MILLIS = 4_000;
    private static final long MAX_FEEDBACK_GAP_NANOS = 250_000_000L;
    private static final int MAX_CELLS_WITHOUT_WAYPOINT = 64;
    private static final int MAX_VISITS_TO_SAME_CELL = 3;
    private final List<AStarPlanner.Cell> originalRoute;
    private final boolean exploreOnReturn;
    private final Map<AStarPlanner.Cell, Integer> visits = new HashMap<>();
    private AStarPlanner.Cell lastMovementCell;
    private int transitionsWithoutWaypoint;
    private long lastMovementMillis = -1;
    private State state=State.WAITING_FOR_LOCALIZATION;
    private int waypointIndex=0;
    private int rejoinIndex=-1;
    private List<AStarPlanner.Cell> activePath=Collections.emptyList();

    public NavigationEngine(List<AStarPlanner.Cell> route) {
        this(route, false);
    }

    NavigationEngine(List<AStarPlanner.Cell> route, boolean exploreOnReturn) {
        this.exploreOnReturn = exploreOnReturn;
        if(route==null || route.size()<2) throw new IllegalArgumentException("Route requires at least two cells");
        originalRoute=Collections.unmodifiableList(new ArrayList<>(route));
    }

    private AStarPlanner.Cell dispatchedFrom, dispatchedTo;
    private long dispatchedAtMillis;
    private long lastFeedbackFrame = Long.MIN_VALUE;
    private boolean feedbackInterrupted;
    private boolean receivedStationaryFeedback;
    private boolean returningToStand;

    /**
     * Records a movement command after the actuator accepts it. The next
     * command must come from a newer observation than the one used here.
     */
    public synchronized void stepDispatched(AStarPlanner.Cell from, AStarPlanner.Cell to,
                                              long frameNanos, long nowMillis) {
        if (dispatchedTo != null || from == null || to == null || nowMillis < 0
                || frameNanos != lastFeedbackFrame
                || Math.abs((long) from.x - to.x) + Math.abs((long) from.y - to.y) != 1) {
            throw new IllegalArgumentException("Invalid step dispatch");
        }
        dispatchedFrom = from;
        dispatchedTo = to;
        dispatchedAtMillis = nowMillis;
        feedbackInterrupted = false;
        receivedStationaryFeedback = false;
    }

    /**
     * Plans only from a fresh observation. A command that leaves the player
     * in the same tile temporarily blocks its destination, allowing A* to
     * find an alternate route through mapped terrain.
     */
    public synchronized Decision updateWithFeedback(GridMap map, AStarPlanner.Cell observedPosition,
                                                     double confidence, long frameNanos, long nowMillis) {
        if (frameNanos <= lastFeedbackFrame) {
            return new Decision(State.WAITING_FOR_STEP, null, "Aguardando novo quadro do minimapa.");
        }
        long previousFrame = lastFeedbackFrame;
        lastFeedbackFrame = frameNanos;
        boolean localized = observedPosition != null && Double.isFinite(confidence)
                && confidence >= MIN_CONFIDENCE && confidence <= 1;
        if (state == State.STALLED) return stalled();
        if (localized && exploreOnReturn
                && map.terrain(observedPosition.x, observedPosition.y) == GridMap.UNKNOWN) {
            map.setTerrain(observedPosition.x, observedPosition.y, GridMap.FREE);
            map.clearTemporary(observedPosition.x, observedPosition.y);
        }
        if (dispatchedTo != null) {
            if (!localized) {
                feedbackInterrupted = true;
                return update(map, null, confidence, nowMillis);
            }
            if (observedPosition.equals(dispatchedFrom)) {
                if (feedbackInterrupted || (!receivedStationaryFeedback
                        && frameNanos - previousFrame > MAX_FEEDBACK_GAP_NANOS)) {
                    dispatchedAtMillis = nowMillis;
                    feedbackInterrupted = false;
                }
                receivedStationaryFeedback = true;
                if (nowMillis - dispatchedAtMillis < 450) {
                    return new Decision(State.WAITING_FOR_STEP, null, "Aguardando deslocamento do personagem.");
                }
                if (map.canEnter(dispatchedTo.x, dispatchedTo.y, nowMillis, exploreOnReturn)) {
                    map.blockTemporarily(dispatchedTo.x, dispatchedTo.y, nowMillis + 1500);
                }
            } else if (!observedPosition.equals(dispatchedTo) && !activePath.contains(observedPosition)) {
                returningToStand = true;
            }
            dispatchedFrom = dispatchedTo = null;
        } else if (localized && !originalRoute.contains(observedPosition) && !activePath.contains(observedPosition)) {
            returningToStand = true;
        }
        if (returningToStand && localized) {
            AStarPlanner.Cell stand = originalRoute.get(0);
            if (!stand.equals(observedPosition)) {
                if (!map.isWalkable(observedPosition.x, observedPosition.y, nowMillis)) {
                    return new Decision(State.RECOVERING, null, "Fora do mapa conhecido. Aguardando posição.");
                }
                List<AStarPlanner.Cell> path = AStarPlanner.findPath(map, observedPosition, stand, nowMillis, false);
                if (path.isEmpty() && exploreOnReturn) {
                    path = AStarPlanner.findPath(map, observedPosition, stand, nowMillis, false, true);
                }
                if (path.size() < 2) {
                    return new Decision(State.NO_PATH, null, "Sem caminho mapeado para retornar ao Stand.");
                }
                if (progressTimedOut(observedPosition, nowMillis)) return stalled();
                activePath = path;
                state = State.RETURNING_TO_STAND;
                return new Decision(state, path.get(1), "Voltando ao último Stand ou ao início da rota.");
            }
            returningToStand = false;
            waypointIndex = 0;
            rejoinIndex = -1;
            activePath = Collections.emptyList();
        }
        return update(map, observedPosition, confidence, nowMillis);
    }

    synchronized void returnToSegmentStart() {
        returningToStand = true;
    }

    synchronized boolean isOffCourse(AStarPlanner.Cell cell, long frameNanos) {
        if (frameNanos <= lastFeedbackFrame || cell.equals(dispatchedFrom)
                || cell.equals(dispatchedTo) || activePath.contains(cell)) return false;
        return dispatchedTo != null || !originalRoute.contains(cell);
    }

    public synchronized Decision update(GridMap map, AStarPlanner.Cell observedPosition,
                                        double confidence, long nowMillis) {
        if(map==null) throw new IllegalArgumentException("Map is required");
        if (state == State.STALLED) return stalled();
        if(!Double.isFinite(confidence) || confidence<MIN_CONFIDENCE || confidence>1.0 || observedPosition==null) {
            state=State.WAITING_FOR_LOCALIZATION;
            lastMovementMillis = -1;
            return new Decision(state,null,"Localização incerta: movimento bloqueado.");
        }
        if(!map.contains(observedPosition.x,observedPosition.y)
                || !map.isWalkable(observedPosition.x,observedPosition.y,nowMillis)) {
            state=State.RECOVERING;
            lastMovementMillis = -1;
            activePath=Collections.emptyList();
            return new Decision(state,null,"Posição observada inválida; aguardando nova localização.");
        }

        int exact=exactRouteIndex(observedPosition);
        if(exact>=0) {
            if (exact > waypointIndex) {
                waypointIndex = exact;
                visits.clear();
                transitionsWithoutWaypoint = 0;
                lastMovementCell = null;
            }
            if(rejoinIndex>=0 && exact>=rejoinIndex) rejoinIndex=-1;
        } else if((rejoinIndex<0 && nearestRouteDistanceSquared(observedPosition)>4)
                || (rejoinIndex>=0 && nearestActivePathDistanceSquared(observedPosition)>4)) {
            state=State.RECOVERING;
            lastMovementMillis = -1;
            rejoinIndex=-1;
            activePath=Collections.emptyList();
            // A reliable fix on mapped walkable terrain is sufficient to try A*.
            // Unknown or blocked terrain is still rejected above.
            // Do not stop merely because the player is far from the old path.
        }

        // If the immediate recorded waypoint becomes free again, prefer it over
        // the farther detour target and merge back onto the untouched route.
        if(rejoinIndex>=0 && waypointIndex+1<originalRoute.size()) {
            AStarPlanner.Cell immediate=originalRoute.get(waypointIndex+1);
            if(map.isWalkable(immediate.x,immediate.y,nowMillis)) rejoinIndex=-1;
        }

        if(waypointIndex>=originalRoute.size()-1) {
            state=State.ARRIVED;
            activePath=Collections.emptyList();
            return new Decision(state,observedPosition,"Destino alcançado.");
        }

        // Keep the current rejoin target while traversing a detour. If it becomes
        // unreachable, try a later waypoint without ever editing the recorded route.
        int candidateIndex = rejoinIndex>=0 ? rejoinIndex : waypointIndex+1;
        List<AStarPlanner.Cell> path=Collections.emptyList();
        int chosen=-1;
        for(int i=candidateIndex;i<originalRoute.size();i++) {
            AStarPlanner.Cell candidate=originalRoute.get(i);
            if (candidate.equals(observedPosition)) continue;
            path=AStarPlanner.findPath(map,observedPosition,candidate,nowMillis,false);
            if(!path.isEmpty()) { chosen=i; break; }
        }
        if(path.isEmpty()) {
            state=State.NO_PATH;
            lastMovementMillis = -1;
            rejoinIndex=-1;
            activePath=Collections.emptyList();
            return new Decision(state,null,"Sem caminho seguro; rota original preservada.");
        }

        if (progressTimedOut(observedPosition, nowMillis)) return stalled();
        rejoinIndex=chosen;
        activePath=path;
        boolean direct=chosen==waypointIndex+1 && path.size()<=2;
        state=direct?State.FOLLOWING_ROUTE:State.DETOUR;
        AStarPlanner.Cell next=path.get(1);
        return new Decision(state,next,direct?"Seguindo rota gravada.":"Desvio temporário; retornando a um ponto original da hunt.");
    }

    private boolean progressTimedOut(AStarPlanner.Cell position, long nowMillis) {
        if (position.equals(lastMovementCell)) {
            if (lastMovementMillis < 0) lastMovementMillis = nowMillis;
            return nowMillis >= lastMovementMillis && nowMillis - lastMovementMillis >= MAX_IDLE_MILLIS;
        }
        lastMovementCell = position;
        lastMovementMillis = nowMillis;
        int cellVisits = visits.getOrDefault(position, 0) + 1;
        visits.put(position, cellVisits);
        return ++transitionsWithoutWaypoint > MAX_CELLS_WITHOUT_WAYPOINT
                || cellVisits > MAX_VISITS_TO_SAME_CELL;
    }

    private Decision stalled() {
        state = State.STALLED;
        activePath = Collections.emptyList();
        rejoinIndex = -1;
        return new Decision(state, null, "Percurso sem progresso. Inicie uma nova execução após verificar a posição.");
    }

    private int exactRouteIndex(AStarPlanner.Cell position) {
        int next = waypointIndex + 1;
        if (next < originalRoute.size() && originalRoute.get(next).equals(position)) return next;
        if (originalRoute.get(waypointIndex).equals(position)) return waypointIndex;
        if (rejoinIndex >= 0 && originalRoute.get(rejoinIndex).equals(position)) return rejoinIndex;
        // A detour may cross tiles from a later part of the route. Crossing
        // them on the planned path does not finish the current detour.
        if (rejoinIndex >= 0 && activePath.contains(position)) return -1;

        // At a crossing, an observation alone cannot say which visit it represents.
        int match = -1;
        for (int i = 0; i < originalRoute.size(); i++) {
            if (!originalRoute.get(i).equals(position)) continue;
            if (match >= 0) return -1;
            match = i;
        }
        // An unexpected fix at the destination does not complete the hunt.
        return match == originalRoute.size() - 1 || match < waypointIndex ? -1 : match;
    }
    private long nearestActivePathDistanceSquared(AStarPlanner.Cell p) {
        if(activePath.isEmpty()) return Long.MAX_VALUE;
        long best=Long.MAX_VALUE;
        for(AStarPlanner.Cell c:activePath) {
            long dx=c.x-p.x,dy=c.y-p.y;
            best=Math.min(best,dx*dx+dy*dy);
        }
        return best;
    }
    private long nearestRouteDistanceSquared(AStarPlanner.Cell p) {
        long best=Long.MAX_VALUE;
        for(AStarPlanner.Cell c:originalRoute) {
            long dx=c.x-p.x,dy=c.y-p.y;
            best=Math.min(best,dx*dx+dy*dy);
        }
        return best;
    }
    public List<AStarPlanner.Cell> originalRoute(){return originalRoute;}
    public synchronized State state(){return state;}
    public synchronized int waypointIndex(){return waypointIndex;}
    public synchronized int rejoinIndex(){return rejoinIndex;}
    public synchronized List<AStarPlanner.Cell> activePath(){return Collections.unmodifiableList(new ArrayList<>(activePath));}

    public static final class Decision {
        public final State state;
        public final AStarPlanner.Cell nextCell;
        public final String reason;
        Decision(State state,AStarPlanner.Cell nextCell,String reason){this.state=state;this.nextCell=nextCell;this.reason=reason;}
        public boolean mayMove(){return nextCell!=null && (state==State.FOLLOWING_ROUTE || state==State.DETOUR || state==State.RETURNING_TO_STAND);}
    }
}
