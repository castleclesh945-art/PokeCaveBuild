package com.bielhazzard.mobile.nav;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * Safety-first route follower.
 * The recorded route is immutable; temporary obstacles affect only the detour plan.
 * No movement command is produced while localization is uncertain.
 */
public final class NavigationEngine {
    public enum State { WAITING_FOR_LOCALIZATION, FOLLOWING_ROUTE, DETOUR, RECOVERING, ARRIVED, NO_PATH }
    public static final double MIN_CONFIDENCE = 0.82;
    private final List<AStarPlanner.Cell> originalRoute;
    private State state=State.WAITING_FOR_LOCALIZATION;
    private int waypointIndex=0;
    private List<AStarPlanner.Cell> activePath=Collections.emptyList();

    public NavigationEngine(List<AStarPlanner.Cell> route) {
        if(route==null || route.size()<2) throw new IllegalArgumentException("Route requires at least two cells");
        originalRoute=Collections.unmodifiableList(new ArrayList<>(route));
    }
    public synchronized Decision update(GridMap map, AStarPlanner.Cell observedPosition,
                                        double confidence, long nowMillis) {
        if(confidence<MIN_CONFIDENCE || observedPosition==null) {
            state=State.WAITING_FOR_LOCALIZATION;
            activePath=Collections.emptyList();
            return new Decision(state,null,"Localização incerta: movimento bloqueado.");
        }
        int nearest=nearestRouteIndex(observedPosition);
        if(nearest<0) {
            state=State.RECOVERING;
            activePath=Collections.emptyList();
            return new Decision(state,null,"Posição fora do corredor conhecido; aguardando relocalização segura.");
        }
        if(nearest>waypointIndex) waypointIndex=nearest;
        if(waypointIndex>=originalRoute.size()-1) {
            state=State.ARRIVED;
            activePath=Collections.emptyList();
            return new Decision(state,observedPosition,"Destino alcançado.");
        }
        AStarPlanner.Cell target=originalRoute.get(waypointIndex+1);
        boolean direct=map.isWalkable(target.x,target.y,nowMillis);
        List<AStarPlanner.Cell> path=AStarPlanner.findPath(map,observedPosition,target,nowMillis);
        if(path.isEmpty()) {
            state=State.NO_PATH; activePath=Collections.emptyList();
            return new Decision(state,null,"Sem caminho seguro; rota original preservada.");
        }
        activePath=path;
        state=direct && path.size()<=2 ? State.FOLLOWING_ROUTE : State.DETOUR;
        AStarPlanner.Cell next=path.size()>1?path.get(1):target;
        return new Decision(state,next,state==State.DETOUR?"Desvio temporário; destino original mantido.":"Seguindo rota gravada.");
    }
    private int nearestRouteIndex(AStarPlanner.Cell p) {
        int best=-1; long distance=Long.MAX_VALUE;
        for(int i=Math.max(0,waypointIndex-2);i<originalRoute.size();i++) {
            AStarPlanner.Cell c=originalRoute.get(i);
            long dx=c.x-p.x,dy=c.y-p.y,d=dx*dx+dy*dy;
            if(d<distance){distance=d;best=i;}
            if(d==0) return i;
        }
        return distance<=4?best:-1;
    }
    public List<AStarPlanner.Cell> originalRoute(){return originalRoute;}
    public synchronized State state(){return state;}
    public synchronized int waypointIndex(){return waypointIndex;}
    public static final class Decision {
        public final State state; public final AStarPlanner.Cell nextCell; public final String reason;
        Decision(State state,AStarPlanner.Cell nextCell,String reason){this.state=state;this.nextCell=nextCell;this.reason=reason;}
        public boolean mayMove(){return nextCell!=null && (state==State.FOLLOWING_ROUTE || state==State.DETOUR);}
    }
}
