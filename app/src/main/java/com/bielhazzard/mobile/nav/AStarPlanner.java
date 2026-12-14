package com.bielhazzard.mobile.nav;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.PriorityQueue;

/** Deterministic 8-way A*; diagonal corner cutting is forbidden. */
public final class AStarPlanner {
    private static final int[] DX = {1,-1,0,0,1,1,-1,-1};
    private static final int[] DY = {0,0,1,-1,1,-1,1,-1};
    private static final double[] COST = {1,1,1,1,1.41421356237,1.41421356237,1.41421356237,1.41421356237};
    private AStarPlanner() {}

    public static List<Cell> findPath(GridMap map, Cell start, Cell goal, long nowMillis) {
        return findPath(map, start, goal, nowMillis, true);
    }

    static List<Cell> findPath(GridMap map, Cell start, Cell goal, long nowMillis, boolean allowDiagonals) {
        return findPath(map, start, goal, nowMillis, allowDiagonals, false);
    }

    static List<Cell> findPath(GridMap map, Cell start, Cell goal, long nowMillis,
                               boolean allowDiagonals, boolean allowUnknown) {
        if (map == null || start == null || goal == null) throw new IllegalArgumentException("Null navigation input");
        if (!map.isWalkable(start.x,start.y,nowMillis) || !map.isWalkable(goal.x,goal.y,nowMillis))
            return Collections.emptyList();
        int w=map.width(), h=map.height(), size=w*h;
        double[] g=new double[size]; java.util.Arrays.fill(g,Double.POSITIVE_INFINITY);
        int[] parent=new int[size]; java.util.Arrays.fill(parent,-1);
        boolean[] closed=new boolean[size];
        PriorityQueue<Node> open=new PriorityQueue<>(Comparator.comparingDouble((Node n)->n.f)
                .thenComparingDouble(n->n.g).thenComparingInt(n->n.index));
        int s=start.y*w+start.x, target=goal.y*w+goal.x;
        g[s]=0; open.add(new Node(s,0,heuristic(start,goal)));
        while(!open.isEmpty()) {
            Node n=open.poll();
            if(closed[n.index] || n.g != g[n.index]) continue;
            if(n.index==target) return reconstruct(parent,target,w);
            closed[n.index]=true;
            int x=n.index%w, y=n.index/w;
            for(int d=0;d<(allowDiagonals ? 8 : 4);d++) {
                int nx=x+DX[d], ny=y+DY[d];
                if(!map.canEnter(nx,ny,nowMillis,allowUnknown)) continue;
                if(d>=4 && (!map.isWalkable(x+DX[d],y,nowMillis) || !map.isWalkable(x,y+DY[d],nowMillis))) continue;
                int ni=ny*w+nx;
                if(closed[ni]) continue;
                double candidate=n.g+COST[d]+(map.terrain(nx,ny)==GridMap.UNKNOWN ? 2 : 0);
                if(candidate<g[ni]) {
                    g[ni]=candidate; parent[ni]=n.index;
                    open.add(new Node(ni,candidate,candidate+heuristic(new Cell(nx,ny),goal)));
                }
            }
        }
        return Collections.emptyList();
    }
    private static double heuristic(Cell a,Cell b) {
        int dx=Math.abs(a.x-b.x), dy=Math.abs(a.y-b.y);
        return Math.max(dx,dy)+(1.41421356237-1.0)*Math.min(dx,dy);
    }
    private static List<Cell> reconstruct(int[] parent,int at,int width) {
        ArrayList<Cell> path=new ArrayList<>();
        while(at>=0) { path.add(new Cell(at%width,at/width)); at=parent[at]; }
        Collections.reverse(path); return path;
    }
    private static final class Node {
        final int index; final double g,f;
        Node(int index,double g,double f){this.index=index;this.g=g;this.f=f;}
    }
    public static final class Cell {
        public final int x,y;
        public Cell(int x,int y){this.x=x;this.y=y;}
        @Override public boolean equals(Object o){return o instanceof Cell && ((Cell)o).x==x && ((Cell)o).y==y;}
        @Override public int hashCode(){return 31*x+y;}
        @Override public String toString(){return "("+x+","+y+")";}
    }
}
