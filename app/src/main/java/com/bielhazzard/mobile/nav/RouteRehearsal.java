package com.bielhazzard.mobile.nav;

import java.util.ArrayList;
import java.util.List;

/** In-memory route diagnostic driven by observed player cells. */
final class RouteRehearsal {
    private static final int MAX_CELLS = 2048;
    private static final long MAX_NO_PROGRESS_MILLIS = 12_000;
    private final GridMap traversed;
    private final List<AStarPlanner.Cell> trail = new ArrayList<>();
    private final List<Integer> stands = new ArrayList<>();
    private boolean recording;
    private boolean ready;
    private boolean driving;
    private boolean repeatDriving;
    private long lastDriveFrame;
    private long retryDriveAt;
    private AStarPlanner.Cell lastDrivePosition;
    private long lastDriveProgressAt;
    private NavigationEngine engine;
    private boolean returningToStart;
    private AStarPlanner.Cell recoveryStand;
    private int segmentStart;
    private int nextStand;
    private String status = "";

    RouteRehearsal(int width, int height) {
        traversed = new GridMap(width, height);
    }

    void toggleRecording(AStarPlanner.Cell cell) {
        if (recording) {
            finishRecording();
            return;
        }
        if (!inside(cell)) {
            status = "Posição em SQMs indisponível para traçar.";
            return;
        }
        reset();
        recording = true;
        append(cell);
    }

    private void finishRecording() {
        recording = false;
        ready = trail.size() >= 2;
        status = ready ? "Rota SQM pronta. Toque em Rodar SQM ou Simular."
                : "Traçado incompleto. Percorra pelo menos dois SQMs com leitura válida.";
    }

    private boolean prepareRun(AStarPlanner.Cell cell, boolean automatic) {
        if (recording) finishRecording();
        if (!ready) {
            status = "Trace uma rota com pelo menos dois SQMs reconhecidos.";
        } else if (!inside(cell)) {
            status = "Rota salva. Aguardando posição válida em SQMs.";
        } else {
            List<AStarPlanner.Cell> approach = AStarPlanner.findPath(traversed, cell, trail.get(0), 0, false);
            if (approach.isEmpty() && !automatic) {
                status = "Rota registrada. Sem caminho conhecido da posição atual até a rota.";
                return false;
            }
            segmentStart = nextStand = 0;
            returningToStart = approach.size() > 1;
            if (returningToStart) engine = new NavigationEngine(approach, automatic);
            else startSegment();
            return true;
        }
        return false;
    }

    boolean markStand(AStarPlanner.Cell cell) {
        if (!recording || !trail.get(trail.size() - 1).equals(cell)) {
            status = "Para marcar um Stand em SQMs, trace a rota e aguarde uma posição válida.";
            return false;
        }
        int index = trail.size() - 1;
        if (index == 0 || (!stands.isEmpty() && stands.get(stands.size() - 1) == index)) return false;
        stands.add(index);
        status = "Stand registrado no SQM atual.";
        return true;
    }

    void simulate(AStarPlanner.Cell cell) {
        if (engine != null) {
            engine = null;
            status = "Simulação interrompida.";
            return;
        }
        if (!prepareRun(cell, false)) return;
        status = returningToStart ? "Simulando retorno ao início da rota."
                : "Simulação iniciada. Faça os movimentos indicados.";
    }

    void observe(AStarPlanner.Cell cell, double confidence, long nowMillis) {
        if (recording) {
            if (!inside(cell)) {
                status = "Traçado pausado: aguardando recuperar a posição.";
                return;
            }
            AStarPlanner.Cell previous = trail.get(trail.size() - 1);
            if (previous.equals(cell)) return;
            if (Math.abs(cell.x - previous.x) + Math.abs(cell.y - previous.y) != 1
                    || trail.size() >= MAX_CELLS) {
                recording = false;
                status = "Traçado interrompido: salto de SQM ou limite atingido.";
                return;
            }
            append(cell);
        } else if (engine != null && !driving) {
            NavigationEngine.Decision decision = engine.update(traversed, cell, confidence, nowMillis);
            if (decision.state == NavigationEngine.State.ARRIVED) {
                advanceSegment();
            } else if (decision.mayMove()) {
                AStarPlanner.Cell next = decision.nextCell;
                String direction = next.x > cell.x ? "leste" : next.x < cell.x ? "oeste"
                        : next.y > cell.y ? "sul" : "norte";
                status = "Simulação: ande 1 SQM para " + direction + ".";
            } else {
                status = decision.reason;
                if (decision.state == NavigationEngine.State.STALLED) engine = null;
            }
        }
    }

    boolean startDriving(AStarPlanner.Cell position) {
        return startDriving(position, false);
    }

    boolean startDriving(AStarPlanner.Cell position, boolean repeat) {
        if (driving || !prepareRun(position, true)) return false;
        repeatDriving = repeat;
        retryDriveAt = 0;
        lastDriveFrame = Long.MIN_VALUE;
        driving = true;
        recoveryStand = null;
        lastDrivePosition = position;
        lastDriveProgressAt = -1;
        status = returningToStart ? "Voltando ao início da rota." : "Navegando pelos SQMs observados.";
        return true;
    }

    boolean drive(AStarPlanner.Cell cell, double confidence, long frameNanos,
                  long nowMillis, java.util.function.IntPredicate send) {
        if (!driving) return false;
        if (lastDriveProgressAt < 0 || (inside(cell) && !cell.equals(lastDrivePosition)
                && Double.isFinite(confidence) && confidence >= NavigationEngine.MIN_CONFIDENCE
                && confidence <= 1)) {
            if (inside(cell)) lastDrivePosition = cell;
            lastDriveProgressAt = nowMillis;
        } else if (!repeatDriving && nowMillis - lastDriveProgressAt >= MAX_NO_PROGRESS_MILLIS) {
            stopDriving();
            status = "Rota SQM parada: sem avanço ou posição recuperada por 12 segundos.";
            return false;
        }
        if (frameNanos <= lastDriveFrame || nowMillis < retryDriveAt) return true;
        lastDriveFrame = frameNanos;
        if (inside(cell) && Double.isFinite(confidence)
                && confidence >= NavigationEngine.MIN_CONFIDENCE && confidence <= 1) {
            if (cell.equals(recoveryStand)) {
                recoveryStand = null;
            } else if (recoveryStand == null && !returningToStart
                    && !stands.isEmpty() && engine.isOffCourse(cell, frameNanos)) {
                targetNearestStand(cell);
            }
        }
        NavigationEngine.Decision decision = engine.updateWithFeedback(
                traversed, cell, confidence, frameNanos, nowMillis);
        if (decision.state == NavigationEngine.State.ARRIVED) {
            advanceSegment();
            if (engine == null && repeatDriving) restartLoop(cell, nowMillis);
            driving = engine != null;
            if (!driving) status = "Rota SQM concluída.";
        } else if (decision.state == NavigationEngine.State.STALLED) {
            if (repeatDriving) {
                retryDriveAt = nowMillis + 1500;
                if (returningToStart) restartLoop(cell, nowMillis);
                else {
                    startSegment();
                    if (recoveryStand != null) engine.returnToSegmentStart();
                }
                status = "Rota ativa. Aguardando para tentar outro caminho.";
            } else {
                stopDriving();
                status = decision.reason;
            }
        } else if (decision.mayMove()) {
            AStarPlanner.Cell next = decision.nextCell;
            int direction = next.y < cell.y ? 0 : next.x > cell.x ? 1 : next.y > cell.y ? 2 : 3;
            if (!send.test(direction)) {
                if (repeatDriving) retryDriveAt = nowMillis + 1500;
                else stopDriving();
                status = "Comando direcional recusado.";
            } else {
                engine.stepDispatched(cell, next, frameNanos, nowMillis);
                status = recoveryStand == null ? decision.reason
                        : "Voltando ao Stand SQM mais próximo.";
            }
        } else if (decision.state != NavigationEngine.State.WAITING_FOR_STEP) {
            status = decision.reason;
        }
        return driving;
    }

    private void restartLoop(AStarPlanner.Cell cell, long nowMillis) {
        segmentStart = nextStand = 0;
        recoveryStand = null;
        AStarPlanner.Cell origin = trail.get(0);
        returningToStart = !origin.equals(cell);
        if (!returningToStart) {
            startSegment();
        } else {
            List<AStarPlanner.Cell> path = AStarPlanner.findPath(traversed, cell, origin, nowMillis, false);
            if (path.size() < 2) {
                engine = new NavigationEngine(java.util.Arrays.asList(origin, origin), true);
                engine.returnToSegmentStart();
            } else {
                engine = new NavigationEngine(path, true);
            }
        }
        status = "Repetindo a rota SQM.";
    }

    private void targetNearestStand(AStarPlanner.Cell cell) {
        int nearest = 0;
        int bestDistance = Integer.MAX_VALUE;
        for (int index = 0; index < stands.size(); index++) {
            AStarPlanner.Cell stand = trail.get(stands.get(index));
            int distance = Math.abs(stand.x - cell.x) + Math.abs(stand.y - cell.y);
            if (distance < bestDistance) {
                nearest = index;
                bestDistance = distance;
            }
        }
        segmentStart = stands.get(nearest);
        nextStand = nearest + 1;
        recoveryStand = trail.get(segmentStart);
        startSegment();
        engine.returnToSegmentStart();
    }

    void stopDriving() {
        if (!driving) return;
        driving = false;
        engine = null;
    }

    private void advanceSegment() {
        if (returningToStart) {
            returningToStart = false;
            startSegment();
            status = "Início alcançado. Seguindo a rota.";
            return;
        }
        int end = segmentEnd();
        boolean stand = nextStand < stands.size();
        engine = null;
        status = stand ? "Stand alcançado." : "Simulação concluída.";
        if (end < trail.size() - 1) {
            segmentStart = end;
            nextStand++;
            startSegment();
        }
    }

    private int segmentEnd() {
        return nextStand < stands.size() ? stands.get(nextStand) : trail.size() - 1;
    }

    private void startSegment() {
        List<AStarPlanner.Cell> segment = trail.subList(segmentStart, segmentEnd() + 1);
        if (segment.size() == 1) segment = java.util.Arrays.asList(segment.get(0), segment.get(0));
        engine = new NavigationEngine(segment, true);
    }

    private boolean inside(AStarPlanner.Cell cell) {
        return cell != null && traversed.contains(cell.x, cell.y);
    }

    boolean markAutomaticStand(AStarPlanner.Cell cell) {
        int distance = trail.size() - 1;
        return recording && distance >= 5 && distance % 5 == 0 && markStand(cell);
    }

    private void append(AStarPlanner.Cell cell) {
        trail.add(cell);
        traversed.setTerrain(cell.x, cell.y, GridMap.FREE);
        status = "Traçando rota SQM: " + trail.size() + " posições. Toque em Traçar para concluir.";
    }

    boolean writeTrace(java.io.DataOutput out) throws java.io.IOException {
        if (trail.size() < 2) return false;
        out.writeInt(trail.size());
        for (AStarPlanner.Cell cell : trail) {
            out.writeInt(cell.x);
            out.writeInt(cell.y);
        }
        out.writeInt(stands.size());
        for (int stand : stands) out.writeInt(stand);
        return true;
    }

    void readTrace(java.io.DataInput in) throws java.io.IOException {
        int count = in.readInt();
        if (count < 2 || count > MAX_CELLS) throw new java.io.IOException("Invalid route length");
        List<AStarPlanner.Cell> cells = new ArrayList<>();
        for (int i = 0; i < count; i++) {
            AStarPlanner.Cell cell = new AStarPlanner.Cell(in.readInt(), in.readInt());
            if (!inside(cell)) throw new java.io.IOException("Invalid route cell");
            if (i > 0) {
                AStarPlanner.Cell previous = cells.get(i - 1);
                if (Math.abs(previous.x - cell.x) + Math.abs(previous.y - cell.y) != 1)
                    throw new java.io.IOException("Non-adjacent route cells");
            }
            cells.add(cell);
        }
        int standCount = in.readInt();
        if (standCount < 0 || standCount >= count) throw new java.io.IOException("Invalid stand count");
        List<Integer> savedStands = new ArrayList<>();
        int previous = 0;
        for (int i = 0; i < standCount; i++) {
            int stand = in.readInt();
            if (stand <= previous || stand >= count) throw new java.io.IOException("Invalid stand");
            savedStands.add(stand);
            previous = stand;
        }
        reset();
        for (AStarPlanner.Cell cell : cells) append(cell);
        stands.addAll(savedStands);
        ready = true;
        status = "Rota SQM recuperada. Aguardando referência visual.";
    }

    String status() { return status; }

    void reset() {
        trail.clear();
        stands.clear();
        traversed.clear();
        recording = ready = driving = returningToStart = false;
        engine = null;
        status = "";
    }
}
