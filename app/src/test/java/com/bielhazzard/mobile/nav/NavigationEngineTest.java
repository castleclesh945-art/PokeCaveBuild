package com.bielhazzard.mobile.nav;

import java.util.Arrays;
import java.util.List;

/** Plain-Java deterministic simulation suite; run by the GitHub Actions workflow. */
public final class NavigationEngineTest {
    private static int assertions;
    public static void main(String[] args) {
        unknownTerrainIsBlocked(); recordingAndFollowing(); temporaryObstacleAndReturn(); detourTraversalAndRejoin(); repeatedWaypointRoute(); movingObstacleExpiry(); movementProgressLimits();
        fullBlockAndLocalizationLoss(); unexpectedDisplacement(); standArrivalAndLongHunt(); visualMotionEstimation(); minimapCandidateCrop(); minimapArtworkScroll(); minimapScaleCalibration(); minimapPositionTracking(); conservativeMinimapMapping(); minimapNavigationPipeline();
        liveCalibration();
        nativeResolutionCalibration();
        sceneCalibration();
        sceneConsensusOnRepeatedFloor();
        routeRehearsal();
        movementFeedback();
        autonomousRouteSegments();
        autonomousDetourRejoinsPendingWaypoint();
        repeatedSqmRoute();
        capturedMinimapDrivesRoute();
        displacedLandmarkRecovery();
        offRouteReturnsToStand();
        System.out.println("NavigationEngineTest: PASS ("+assertions+" assertions)");
    }
    private static GridMap map(int w,int h) {
        GridMap m=new GridMap(w,h);
        for(int y=0;y<h;y++) for(int x=0;x<w;x++) m.setTerrain(x,y,GridMap.FREE);
        return m;
    }
    private static List<AStarPlanner.Cell> route() {
        return Arrays.asList(new AStarPlanner.Cell(0,2),new AStarPlanner.Cell(1,2),
                new AStarPlanner.Cell(2,2),new AStarPlanner.Cell(3,2),new AStarPlanner.Cell(4,2));
    }
    private static void unknownTerrainIsBlocked() {
        GridMap m=new GridMap(3,3);
        check(m.terrain(1,1)==GridMap.UNKNOWN,"unobserved terrain starts unknown");
        check(!m.isWalkable(1,1,0),"unknown terrain is never walkable");
        check(m.terrain(-1,0)==GridMap.WALL,"outside map is treated as blocked");
    }
    private static void recordingAndFollowing() {
        GridMap m=map(6,5); NavigationEngine e=new NavigationEngine(route());
        NavigationEngine.Decision d=e.update(m,new AStarPlanner.Cell(0,2),.99,0);
        check(d.mayMove() && d.nextCell.equals(new AStarPlanner.Cell(1,2)),"follow first recorded waypoint");
        check(e.originalRoute().size()==5,"recorded route retained");
    }
    private static void temporaryObstacleAndReturn() {
        GridMap m=map(6,5); NavigationEngine e=new NavigationEngine(route());
        m.blockTemporarily(1,2,10000);
        NavigationEngine.Decision d=e.update(m,new AStarPlanner.Cell(0,2),.99,1);
        check(d.state==NavigationEngine.State.DETOUR && d.mayMove(),"detour around temporary obstacle");
        check(e.originalRoute().get(1).equals(new AStarPlanner.Cell(1,2)),"temporary obstacle never edits route");
        m.clearTemporary(1,2);
        d=e.update(m,new AStarPlanner.Cell(0,2),.99,2);
        check(d.state==NavigationEngine.State.FOLLOWING_ROUTE,"return to original route");
    }
    private static void detourTraversalAndRejoin() {
        GridMap m=map(6,5); NavigationEngine e=new NavigationEngine(route());
        m.blockTemporarily(1,2,10000);
        AStarPlanner.Cell position=new AStarPlanner.Cell(0,2);
        NavigationEngine.Decision d=e.update(m,position,.99,1);
        check(d.state==NavigationEngine.State.DETOUR && d.mayMove(),"detour begins");
        int guard=0;
        while(d.state==NavigationEngine.State.DETOUR && guard++<10) {
            position=d.nextCell;
            d=e.update(m,position,.99,guard+1);
        }
        check(guard<10,"detour traversal terminates");
        check(position.equals(new AStarPlanner.Cell(2,2)),"detour rejoins a later original waypoint");
        check(d.state==NavigationEngine.State.FOLLOWING_ROUTE,"normal route resumes after rejoin");
        check(e.originalRoute().get(1).equals(new AStarPlanner.Cell(1,2)),"recorded route remains unchanged after traversal");
        check(d.nextCell.equals(new AStarPlanner.Cell(3,2)),"next step follows original route");
    }
    private static void repeatedWaypointRoute() {
        GridMap m = map(6, 6);
        AStarPlanner.Cell start = new AStarPlanner.Cell(1, 2);
        AStarPlanner.Cell crossing = new AStarPlanner.Cell(2, 2);
        AStarPlanner.Cell turnaround = new AStarPlanner.Cell(3, 2);
        NavigationEngine engine = new NavigationEngine(Arrays.asList(start, crossing,
                turnaround, crossing, start));
        check(engine.update(m, start, .99, 0).nextCell.equals(crossing),
                "a loop starts at the first waypoint");
        check(engine.update(m, crossing, .99, 1).nextCell.equals(turnaround),
                "first crossing visit follows the outgoing leg");
        check(engine.update(m, turnaround, .99, 2).nextCell.equals(crossing),
                "turnaround follows the return leg");
        check(engine.update(m, crossing, .99, 3).nextCell.equals(start),
                "second crossing visit advances the return leg");
        check(engine.update(m, start, .99, 4).state == NavigationEngine.State.ARRIVED,
                "the final visit to the start completes the loop");
    }

    private static void movingObstacleExpiry() {
        GridMap m=map(5,5); m.blockTemporarily(1,2,10);
        m.blockTemporarily(1,2,5);
        check(!m.isWalkable(1,2,9),"an older observation cannot shorten an obstacle's expiry");
        check(m.isWalkable(1,2,10),"moving obstacle expires");
    }
    private static void movementProgressLimits() {
        GridMap m = map(6, 5);
        AStarPlanner.Cell origin = route().get(0);
        NavigationEngine idle = new NavigationEngine(route());
        check(idle.update(m, origin, .99, 0).mayMove(), "initial movement is permitted");
        check(idle.update(m, origin, .99, 4000).state == NavigationEngine.State.STALLED,
                "prolonged lack of movement blocks more commands");
        check(!idle.update(m, route().get(1), .99, 4500).mayMove(),
                "a stalled execution cannot spontaneously resume");

        NavigationEngine detour = new NavigationEngine(route());
        m.blockTemporarily(1, 2, 10000);
        AStarPlanner.Cell offRoute = new AStarPlanner.Cell(0, 1);
        NavigationEngine.Decision decision = null;
        for (int i = 0; i < 7; i++) {
            decision = detour.update(m, i % 2 == 0 ? origin : offRoute, .99, i * 100);
        }
        check(decision.state == NavigationEngine.State.STALLED && !decision.mayMove(),
                "cycling between two cells cannot indefinitely continue the detour");

        NavigationEngine paused = new NavigationEngine(route());
        paused.update(m, origin, .99, 0);
        paused.update(m, null, 0, 1000);
        check(paused.update(m, origin, .99, 7000).mayMove(),
                "time spent waiting for localization is not counted as attempted movement");
    }

    private static void fullBlockAndLocalizationLoss() {
        GridMap m=map(5,5); NavigationEngine e=new NavigationEngine(route());
        for(int y=0;y<5;y++) m.setTerrain(1,y,GridMap.WALL);
        NavigationEngine.Decision d=e.update(m,new AStarPlanner.Cell(0,2),.99,0);
        check(d.state==NavigationEngine.State.NO_PATH && !d.mayMove(),"no path means stop");
        d=e.update(m,new AStarPlanner.Cell(0,2),.2,1);
        check(d.state==NavigationEngine.State.WAITING_FOR_LOCALIZATION && !d.mayMove(),"lost localization means no random movement");
        d=e.update(m,new AStarPlanner.Cell(0,2),Double.NaN,2);
        check(d.state==NavigationEngine.State.WAITING_FOR_LOCALIZATION && !d.mayMove(),"NaN localization confidence is rejected");
    }
    private static void unexpectedDisplacement() {
        GridMap m=map(7,5); NavigationEngine e=new NavigationEngine(route());
        NavigationEngine.Decision d=e.update(m,new AStarPlanner.Cell(3,2),.97,0);
        check(d.nextCell.equals(new AStarPlanner.Cell(4,2)),"relocalize on known route ahead");
        d=e.update(m,new AStarPlanner.Cell(6,4),.99,1);
        check(d.state==NavigationEngine.State.DETOUR && d.mayMove(),"mapped distant displacement can return to route");
        AStarPlanner.Cell position = new AStarPlanner.Cell(6,4);
        for (int i=0; i<12 && d.mayMove(); i++) {
            position=d.nextCell;
            d=e.update(m,position,.99,i+2);
        }
        check(d.state==NavigationEngine.State.ARRIVED && position.equals(route().get(4)),
                "distant mapped displacement reaches the original destination");
        NavigationEngine unknown = new NavigationEngine(route());
        m.setTerrain(6,4,GridMap.UNKNOWN);
        d=unknown.update(m,new AStarPlanner.Cell(6,4),.99,20);
        check(d.state==NavigationEngine.State.RECOVERING && !d.mayMove(),
                "unmapped displacement still waits safely");
    }
    private static void standArrivalAndLongHunt() {
        GridMap m=map(6,5); NavigationEngine e=new NavigationEngine(route());
        for(int i=0;i<4;i++) {
            AStarPlanner.Cell p=route().get(i);
            NavigationEngine.Decision d=e.update(m,p,.99,i);
            check(d.mayMove(),"hunt waypoint "+i);
        }
        NavigationEngine.Decision d=e.update(m,route().get(4),.99,10);
        check(d.state==NavigationEngine.State.ARRIVED,"stand arrival");
        for(int cycle=0;cycle<1000;cycle++) {
            NavigationEngine fresh=new NavigationEngine(route());
            check(fresh.originalRoute().size()==5,"hunt repeat cycle "+cycle);
        }
    }
    private static void visualMotionEstimation() {
        int w=128,h=96; byte[] a=new byte[w*h], b=new byte[w*h];
        int seed=17;
        for(int i=0;i<a.length;i++) {
            seed=(seed*1103515245+12345)&0x7fffffff;
            a[i]=(byte)(seed>>>16);
        }
        for(int y=1;y<h;y++) for(int x=2;x<w;x++)
            b[y*w+x]=a[(y-1)*w+x-2];
        BlockMotionEstimator.Estimate motion=BlockMotionEstimator.estimate(a,b,w,h,16,4);
        check(motion.valid,"textured frames produce a valid motion estimate");
        check(motion.dx==2 && motion.dy==1,"block matching recovers synthetic frame translation");
        byte[] beyondSearch=new byte[w*h];
        for(int y=1;y<h;y++) for(int x=6;x<w;x++)
            beyondSearch[y*w+x]=a[(y-1)*w+x-6];
        BlockMotionEstimator.Estimate clipped=BlockMotionEstimator.estimate(a,beyondSearch,w,h,16,4);
        check(!clipped.valid,"motion pinned to search boundary is rejected instead of clipped");
        byte[] reverseShift=new byte[w*h];
        for(int y=0;y<h-2;y++) for(int x=0;x<w-3;x++)
            reverseShift[y*w+x]=a[(y+2)*w+x+3];
        BlockMotionEstimator.Estimate reverse=BlockMotionEstimator.estimate(
                a,reverseShift,w,h,16,4);
        check(reverse.valid && reverse.dx==-3 && reverse.dy==-2,
                "negative horizontal and vertical map scroll is recovered with correct direction");
        // Exercise every direction and several sub-search-radius magnitudes.
        // This catches sign swaps and axis coupling that a single diagonal misses.
        for(int dy=-3;dy<=3;dy++) for(int dx=-3;dx<=3;dx++) {
            if(dx==0 && dy==0) continue;
            byte[] translated=new byte[w*h];
            for(int sy=0;sy<h;sy++) for(int sx=0;sx<w;sx++) {
                int tx=sx+dx, ty=sy+dy;
                if(tx>=0 && tx<w && ty>=0 && ty<h)
                    translated[ty*w+tx]=a[sy*w+sx];
            }
            BlockMotionEstimator.Estimate vector=BlockMotionEstimator.estimate(
                    a,translated,w,h,16,4);
            check(vector.valid && vector.dx==dx && vector.dy==dy,
                    "motion direction and magnitude recovered for vector "+dx+","+dy);
        }
        byte[] flat=new byte[w*h];
        BlockMotionEstimator.Estimate noTexture=BlockMotionEstimator.estimate(flat,flat,w,h,16,4);
        check(!noTexture.valid,"flat frames do not invent a motion vector");
        byte[] brighter=new byte[w*h];
        for(int i=0;i<a.length;i++) brighter[i]=(byte)Math.min(255,(a[i]&255)+18);
        BlockMotionEstimator.Estimate brightnessShift=BlockMotionEstimator.estimate(
                a,brighter,w,h,16,4);
        check(brightnessShift.valid && brightnessShift.dx==0 && brightnessShift.dy==0,
                "global brightness change does not create false map movement");
        byte[] repeated=new byte[w*h], repeatedShift=new byte[w*h];
        for(int y=0;y<h;y++) for(int x=0;x<w;x++)
            repeated[y*w+x]=(byte)((((x%8)<4)^((y%8)<4)) ? 220 : 30);
        for(int y=1;y<h;y++) for(int x=2;x<w;x++)
            repeatedShift[y*w+x]=repeated[(y-1)*w+x-2];
        BlockMotionEstimator.Estimate ambiguous=BlockMotionEstimator.estimate(
                repeated,repeatedShift,w,h,16,4);
        check(!ambiguous.valid,
                "repeating tile patterns with ambiguous matches cannot invent global movement");
    }
    private static void minimapCandidateCrop() {
        int w=768,h=346; byte[] pixels=new byte[w*h];
        for(int y=0;y<h;y++) for(int x=0;x<w;x++) pixels[y*w+x]=(byte)((x+y)&255);
        MinimapRegion.Crop crop=MinimapRegion.isolate(pixels,w,h);
        check(crop!=null,"landscape frame produces a minimap candidate crop");
        check(crop.left==666 && crop.top==7,"candidate crop starts at expected top-right region");
        check(crop.width==96 && crop.height==95,"candidate crop dimensions are stable for reference aspect ratio");
        check(crop.grayscale[0]==pixels[crop.top*w+crop.left],"interior crop copies source pixels");
        check(crop.grayscale[(crop.height/2)*crop.width+crop.width/2]==0,
                "fixed center marker is neutralized before map matching");
        int[] sampled = {0};
        MinimapRegion.Crop direct = MinimapRegion.isolate(w,h,(x,y) -> {
            sampled[0]++;
            return pixels[y*w+x] & 255;
        });
        check(direct != null && Arrays.equals(crop.grayscale,direct.grayscale)
                        && sampled[0] <= crop.width * crop.height + 24,
                "direct screen sampling reads the minimap and checks the frame edges");
        int bar = 36;
        MinimapRegion.Crop padded = MinimapRegion.isolate(w + 2 * bar, h,
                (x,y) -> x < bar || x >= bar + w ? 0 : pixels[y*w+x-bar] & 255);
        check(padded != null && padded.left == crop.left + bar
                        && Arrays.equals(padded.grayscale, crop.grayscale),
                "side bars do not shift the minimap crop relative to game content");
        check(MinimapRegion.isolate(w,h,(x,y) -> -1) == null,
                "unreadable source pixels cannot become a minimap crop");
        check(MinimapRegion.isolate(pixels,h,w)==null,"portrait frame does not assume a top-right minimap layout");
        check(MinimapRegion.isolate(new byte[10],10,1)==null,"invalid frame dimensions are rejected");
        check(MinimapRegion.isolate(new byte[w*h],w,h)==null,
                "flat screen regions are not reported as minimap candidates");
    }

    private static void minimapArtworkScroll() {
        int w=768,h=346; byte[] previous=new byte[w*h], current=new byte[w*h];
        int seed=91;
        for(int i=0;i<previous.length;i++) {
            seed=(seed*1103515245+12345)&0x7fffffff;
            previous[i]=(byte)(seed>>>16);
        }
        // Simulate the map artwork scrolling right 2 and down 1 pixels
        // beneath a stationary center marker.
        for(int y=1;y<h;y++) for(int x=2;x<w;x++)
            current[y*w+x]=previous[(y-1)*w+x-2];
        MinimapRegion.Crop a=MinimapRegion.isolate(previous,w,h);
        MinimapRegion.Crop b=MinimapRegion.isolate(current,w,h);
        MinimapMotionEstimator.Estimate e=MinimapMotionEstimator.estimate(a,b);
        check(e.valid,"textured minimap frames produce a valid scroll estimate");
        check(e.mapDxPixels==2 && e.mapDyPixels==1,
                "minimap estimator reports map artwork displacement, not player displacement");
        
        check(!MinimapMotionEstimator.estimate(a,null).valid,
                "missing minimap crop cannot invent movement");

        byte[] widerScroll = new byte[w*h];
        for (int y=0; y<h; y++) for (int x=5; x<w; x++)
            widerScroll[y*w+x] = previous[y*w+x-5];
        MinimapMotionEstimator.Estimate wider = MinimapMotionEstimator.estimate(
                a, MinimapRegion.isolate(widerScroll,w,h));
        check(wider.valid && wider.mapDxPixels == 5 && wider.mapDyPixels == 0,
                "a wider search confirms scroll beyond the fast search window");

        // A compact animated patch is not evidence that the whole map scrolled.
        byte[] localizedBefore=new byte[w*h], localizedAfter=new byte[w*h];
        int localSeed=701;
        for(int y=65;y<100;y++) for(int x=690;x<730;x++) {
            localSeed=(localSeed*1103515245+12345)&0x7fffffff;
            localizedBefore[y*w+x]=(byte)(localSeed>>>16);
        }
        for(int y=66;y<100;y++) for(int x=692;x<730;x++)
            localizedAfter[y*w+x]=localizedBefore[(y-1)*w+x-2];
        MinimapRegion.Crop localA=MinimapRegion.isolate(localizedBefore,w,h);
        MinimapRegion.Crop localB=MinimapRegion.isolate(localizedAfter,w,h);
        check(!MinimapMotionEstimator.estimate(localA,localB).valid,
                "localized animated patch cannot masquerade as whole-map movement");
    }

    private static void minimapScaleCalibration() {
        MinimapScaleCalibration calibration = new MinimapScaleCalibration();
        check(!calibration.isReady(),"SQM conversion stays disabled before calibration");
        check(!calibration.addSample(-6,0,2,0,Double.NaN,8),
                "NaN confidence cannot calibrate SQM scale");
        check(!calibration.addSample(-6,0,2,0,1.5,8),
                "out-of-range confidence cannot calibrate SQM scale");
        check(!calibration.addSample(0,0,1,0,.95,8),
                "zero pixel movement cannot calibrate a moving axis");
        check(!calibration.addSample(Integer.MIN_VALUE,0,0,1,.95,8),
                "integer overflow cannot bypass the unused horizontal calibration bound");
        check(!calibration.addSample(0,Integer.MAX_VALUE,1,0,.95,8),
                "integer overflow cannot bypass the unused vertical calibration bound");
        check(!calibration.addSample(-6,-99,2,0,.95,8),
                "invalid vertical component rejects the complete calibration sample");
        check(calibration.pixelsPerSqmX()==0 && calibration.pixelsPerSqmY()==0,
                "rejected two-axis sample cannot partially mutate horizontal calibration");
        check(calibration.addSample(-6,0,2,0,.95,8),
                "controlled horizontal movement calibrates horizontal scale");
        check(!calibration.isReady(),"one axis alone is not enough for 2D navigation");
        check(calibration.addSample(0,-9,0,3,.95,8),
                "controlled vertical movement calibrates vertical scale");
        check(calibration.isReady(),"both calibrated axes enable tile conversion");
        check(!calibration.addSample(6,0,2,0,.95,8),
                "calibration rejects artwork that scrolls in the player's direction");
        check(!calibration.addSample(-12,-24,4,3,.95,8),
                "calibration rejects a contradictory axis for the whole sample");
        int[] player = calibration.toPlayerSqm(6,9,.95,8);
        check(player != null && player[0] == -2 && player[1] == -3,
                "player SQM direction is opposite to minimap artwork scroll");
        check(calibration.toPlayerSqm(6,9,.2,8) == null,
                "low-confidence minimap motion cannot become coordinates");
    }

    private static void minimapPositionTracking() {
        MinimapScaleCalibration calibration = new MinimapScaleCalibration();
        calibration.addSample(-6,0,2,0,.95,8);
        calibration.addSample(0,-9,0,3,.95,8);
        MinimapPositionTracker tracker = new MinimapPositionTracker(calibration);
        check(tracker.update(-3,0,.95,8,1_000_000_000L),
                "position tracker accepts a reliable partial-SQM displacement");
        check(tracker.x()==1 && tracker.y()==0,
                "partial pixel displacement is accumulated into relative SQM position");
        check(!tracker.update(-3,0,Double.NaN,8,1_250_000_000L),
                "NaN motion confidence cannot change player position");
        check(!tracker.update(-3,0,1.5,8,1_375_000_000L),
                "out-of-range motion confidence is rejected");
        check(!tracker.update(-3,0,.20,8,1_500_000_000L),
                "low confidence cannot change player position");
        check(tracker.x()==1,"rejected sample preserves last known position");
        check(!tracker.update(0,0,.95,8,4_000_000_000L),
                "long sampling gap requires relocalization");
        check(tracker.lastTimestampNanos()==1_000_000_000L,
                "gap preserves the timestamp of the last trusted position");
        check(!tracker.update(-3,0,.95,8,4_100_000_000L),
                "consecutive frames cannot automatically restore position after a loss");
        check(tracker.x()==1, "uncertain position preserves the last trusted coordinates");
        check(tracker.reanchor(1, 0, -1.0 / 3.0, 0, 4_150_000_000L),
                "a recovered landmark preserves its fractional SQM offset");
        check(tracker.update(2, 0, .95, 8, 4_175_000_000L) && tracker.x() == 0,
                "returning two pixels from the recovered landmark reaches the prior cell");
        tracker.reset();
        check(!tracker.update(100,0,.95,8,4_200_000_000L),
                "implausibly large map jump is rejected");
        check(!tracker.update(Integer.MIN_VALUE,0,.95,8,4_300_000_000L),
                "integer overflow cannot bypass the maximum displacement guard");
        tracker.reset();
        check(tracker.x()==0 && tracker.y()==0 && tracker.lastTimestampNanos()==0,
                "manual reset returns tracker to local origin");
    }

    private static void conservativeMinimapMapping() {
        MinimapMapBuilder builder = new MinimapMapBuilder(9, 9, 4, 4);
        GridMap m = builder.map();
        check(m.terrain(4,4)==GridMap.UNKNOWN,
                "unclassified minimap cells remain unknown");
        check(!builder.observe(0,0,GridMap.FREE,Double.NaN),
                "NaN terrain confidence is rejected");
        check(!builder.observe(0,0,GridMap.FREE,1.5),
                "out-of-range terrain confidence is rejected");
        check(!builder.observe(0,0,GridMap.FREE,.75),
                "weak terrain classification is rejected");
        check(m.terrain(4,4)==GridMap.UNKNOWN,
                "weak classification cannot make a cell walkable");
        check(builder.observe(1,0,GridMap.FREE,.96),
                "high-confidence explicit floor observation is accepted");
        check(m.isWalkable(5,4,0),
                "accepted floor observation becomes traversable");
        check(builder.observe(0,1,GridMap.WALL,.99),
                "high-confidence explicit wall observation is accepted");
        check(!m.isWalkable(4,5,0),
                "observed wall remains blocked");
        check(!builder.observe(1,0,GridMap.WALL,.99),
                "conflicting terrain observation is rejected");
        check(m.terrain(5,4)==GridMap.UNKNOWN,
                "conflicting observations invalidate rather than guess terrain");
        check(!builder.observe(20,0,GridMap.FREE,.99),
                "out-of-bounds terrain observation is rejected");
        check(builder.acceptedObservations()==2 && builder.rejectedObservations()==5
                        && builder.conflicts()==1,
                "map builder exposes accepted, rejected, and conflict counts");
    }


    private static void minimapNavigationPipeline() {
        MinimapScaleCalibration calibration = new MinimapScaleCalibration();
        calibration.addSample(-6,0,2,0,.95,8);
        calibration.addSample(0,-9,0,3,.95,8);
        MinimapNavigationPipeline pipeline =
                new MinimapNavigationPipeline(calibration, 64, 64);
        check(!pipeline.observeTile(0,0,GridMap.FREE,.99),
                "terrain cannot be mapped before a fresh position update");

        int w=768,h=346;
        byte[] before=new byte[w*h], after=new byte[w*h];
        int seed=123;
        for(int i=0;i<before.length;i++) {
            seed=(seed*1103515245+12345)&0x7fffffff;
            before[i]=(byte)(seed>>>16);
        }
        for(int y=1;y<h;y++) for(int x=2;x<w;x++)
            after[y*w+x]=before[(y-1)*w+x-2];
        MinimapRegion.Crop a=MinimapRegion.isolate(before,w,h);
        MinimapRegion.Crop b=MinimapRegion.isolate(after,w,h);
        MinimapNavigationPipeline uncalibrated = new MinimapNavigationPipeline(
                new MinimapScaleCalibration(), 64, 64);
        uncalibrated.acceptFrame(a, 600_000_000L);
        MinimapNavigationPipeline.Update diagnostic = uncalibrated.acceptFrame(b, 1_000_000_000L);
        check(!diagnostic.accepted && diagnostic.motion.valid,
                "capture may show artwork motion without claiming a position before calibration");
        check(!pipeline.acceptFrame(a, 600_000_000L).accepted,
                "the first capture frame is only a reference for comparison");
        MinimapNavigationPipeline.Update update = pipeline.acceptFrame(b, 1_000_000_000L);
        check(update.accepted && pipeline.hasFreshPosition(),
                "valid calibrated minimap scroll updates relative position");
        check(update.playerX==-1 && update.playerY==0,
                "pipeline converts artwork scroll into opposite player movement");
        byte[] disrupted = new byte[before.length];
        for (int i = 0; i < before.length; i++) disrupted[i] = before[before.length - 1 - i];
        MinimapRegion.Crop unreadable = MinimapRegion.isolate(disrupted,w,h);
        check(unreadable != null && !pipeline.acceptFrame(unreadable,1_010_000_000L).accepted
                        && !pipeline.hasFreshPosition(),
                "an unreadable frame pauses navigation while retaining the last usable image");
        check(pipeline.acceptFrame(b,1_020_000_000L).accepted
                        && pipeline.playerX() == -1 && pipeline.playerY() == 0,
                "a clear frame resumes the same position without recalibration");
        check(pipeline.observeTile(0,0,GridMap.FREE,.99),
                "fresh player position anchors explicit terrain observation");
        check(pipeline.map().isWalkable(31,32,0),
                "observed player tile is written at tracked relative coordinates");
        check(pipeline.observeTile(1,0,GridMap.FREE,.99),
                "confirmed neighboring terrain is available to the planner");
        check(pipeline.rememberVerifiedLandmark(-1,0),
                "the current verified position can be saved as a landmark");
        GridMap map = pipeline.map();
        AStarPlanner.Cell start = new AStarPlanner.Cell(31,32);
        AStarPlanner.Cell next = new AStarPlanner.Cell(32,32);
        NavigationEngine engine = new NavigationEngine(Arrays.asList(start, next));
        check(!pipeline.observeTemporaryObstacle(2,0,.99,100),
                "temporary occupancy cannot confirm unknown terrain");
        check(pipeline.observeTemporaryObstacle(1,0,.99,100)
                        && !pipeline.navigate(engine,1_100_000_000L,99).mayMove(),
                "confirmed occupancy blocks a known cell without overwriting it");
        check(next.equals(pipeline.navigate(engine,1_100_000_000L,100).nextCell),
                "pipeline converts relative position into the planner's grid coordinates");
        check(!pipeline.navigate(engine,3_000_000_000L,0).mayMove(),
                "stale capture data cannot authorize movement");
        check(!pipeline.observeTile(1,0,GridMap.FREE,.99),
                "stale localization blocks further map observations");
        check(!pipeline.update(a,b,1_100_000_000L).accepted,
                "motion cannot restore a lost position anchor");
        check(!pipeline.relocalize(a,3_100_000_000L),
                "a nonzero landmark offset cannot restore an exact position");
        check(!pipeline.relocalize(b,1_000_000_000L),
                "a stale landmark observation cannot restore position");
        check(!pipeline.relocalize(b,3_200_000_000L),
                "one matching frame alone cannot restore the old origin");
        check(!pipeline.relocalize(b,3_200_000_000L),
                "the same frame timestamp cannot count twice");
        check(pipeline.relocalize(b,3_250_000_000L),
                "a second unique matching frame restores the old origin");
        check(map.terrain(31,32)==GridMap.FREE
                        && next.equals(pipeline.navigate(engine,3_300_000_000L,0).nextCell),
                "relocalization retains terrain and permits continuing the route");
        check(!pipeline.acceptFrame(null,3_350_000_000L).accepted
                        && !pipeline.navigate(engine,3_400_000_000L,0).mayMove(),
                "a missing crop immediately clears movement authorization");
        check(!pipeline.acceptFrame(b,3_450_000_000L).accepted
                        && !pipeline.acceptFrame(b,3_500_000_000L).accepted,
                "neither a new baseline nor one landmark match can restore position");
        pipeline.interruptCapture();
        check(!pipeline.acceptFrame(b,3_550_000_000L).accepted
                        && !pipeline.acceptFrame(b,3_600_000_000L).accepted
                        && pipeline.acceptFrame(b,3_650_000_000L).accepted,
                "capture restart discards an unconfirmed match and requires two new observations");
        byte[] resized = Arrays.copyOf(before, 720 * 346);
        MinimapRegion.Crop rotated = MinimapRegion.isolate(resized, 720, 346);
        check(rotated != null && !pipeline.acceptFrame(rotated,3_700_000_000L).accepted,
                "a changed capture cannot keep the old localization fresh");
        pipeline.resetPosition();
        check(pipeline.map().terrain(31,32)==GridMap.UNKNOWN,
                "a new origin discards terrain tied to the old origin");
    }

    private static void liveCalibration() {
        int width = 768, height = 346;
        byte[] texture = new byte[width * height];
        new java.util.Random(123).nextBytes(texture);
        MinimapRegion.Crop start = shiftedCrop(texture, width, height, 0, 0);
        MinimapRegion.Crop east = shiftedCrop(texture, width, height, 3, 0);
        MinimapRegion.Crop south = shiftedCrop(texture, width, height, 3, 3);
        MinimapRegion.Crop step = shiftedCrop(texture, width, height, 6, 3);
        MinimapScaleCalibration scale = new MinimapScaleCalibration();
        MinimapNavigationPipeline pipeline = new MinimapNavigationPipeline(scale, 64, 64);
        pipeline.calibrationStep(start, 1, 2_000_000_000L);
        pipeline.calibrationStep(east, 2, 3);
        check(scale.pixelsPerSqmX() == 0, "a stale frame cannot establish a calibration baseline");
        pipeline.resetCalibration();
        pipeline.calibrationStep(start, 4, 4);
        pipeline.calibrationStep(east, 4, 5);
        check(scale.pixelsPerSqmX() == 0, "calibration requires two distinct captured frames");
        pipeline.calibrationStep(east, 5, 5);
        check(scale.pixelsPerSqmX() == 3 && !scale.isReady(), "only the east axis is calibrated");
        pipeline.calibrationStep(east, 6, 6);
        pipeline.interruptCapture();
        pipeline.calibrationStep(south, 7, 7);
        check(!scale.isReady(), "an interruption discards an unfinished pair");
        pipeline.calibrationStep(east, 8, 8);
        check(!scale.isReady(), "a step in the wrong direction cannot calibrate");
        pipeline.calibrationStep(east, 9, 9);
        pipeline.calibrationStep(south, 10, 10);
        check(scale.isReady() && pipeline.hasFreshPosition() && pipeline.playerX() == 0
                && pipeline.playerY() == 0, "completing both axes anchors the relative origin");
        MinimapNavigationPipeline.Update movement = pipeline.acceptFrame(step, 11);
        check(movement.accepted && movement.playerX == 1 && movement.playerY == 0,
                "live frames use the calibrated scale");
        pipeline.interruptCapture();
        check(!pipeline.acceptFrame(south, 12).accepted && !pipeline.acceptFrame(south, 13).accepted
                && pipeline.acceptFrame(south, 14).accepted && pipeline.playerX() == 0,
                "two matching frames recover the calibration origin after interruption");
        pipeline.resetCalibration();
        check(!scale.isReady() && !pipeline.hasFreshPosition(),
                "a new capture session must recalibrate and discard its origin");
    }

    private static void nativeResolutionCalibration() {
        int width = 2400, height = 1080;
        byte[] texture = new byte[width * height];
        new java.util.Random(83).nextBytes(texture);
        MinimapRegion.Crop start = shiftedCrop(texture, width, height, 0, 0);
        MinimapRegion.Crop east = shiftedCrop(texture, width, height, 1, 0);
        MinimapRegion.Crop south = shiftedCrop(texture, width, height, 1, 6);
        MinimapScaleCalibration scale = new MinimapScaleCalibration();
        MinimapNavigationPipeline pipeline = new MinimapNavigationPipeline(scale, 64, 64);
        pipeline.calibrationStep(start, 1, 1);
        check(pipeline.calibrationStep(start, 2, 2).contains("0 px") && !scale.isReady(),
                "a stationary minimap has a specific diagnostic and cannot calibrate");
        pipeline.calibrationStep(start, 3, 3);
        pipeline.calibrationStep(east, 4, 4);
        pipeline.calibrationStep(east, 5, 5);
        pipeline.calibrationStep(south, 6, 6);
        check(scale.isReady() && scale.pixelsPerSqmX() == 1 && scale.pixelsPerSqmY() == 6,
                "native resolution tracks fine and wide SQM motion");
    }

    private static void sceneCalibration() {
        int width = 2400, height = 1080;
        byte[] texture = new byte[width * height];
        new java.util.Random(84).nextBytes(texture);
        MinimapRegion.Crop origin = MinimapRegion.isolateScene(width, height,
                (x, y) -> texture[y * width + x] & 255);
        MinimapRegion.Crop east = MinimapRegion.isolateScene(width, height,
                (x, y) -> texture[y * width + x + 96] & 255);
        MinimapRegion.Crop south = MinimapRegion.isolateScene(width, height,
                (x, y) -> texture[(y + 96) * width + x + 96] & 255);
        MinimapScaleCalibration scale = new MinimapScaleCalibration();
        MinimapNavigationPipeline pipeline = new MinimapNavigationPipeline(scale, 64, 64);
        pipeline.calibrationStep(origin, 1, 1);
        check(pipeline.calibrationPhase() == 1, "automation waits for the east baseline");
        pipeline.calibrationStep(origin, 2, 2);
        check(pipeline.awaitingCalibrationMotion() && pipeline.calibrationPhase() == 1,
                "a stationary frame after a calibration command retains the original scene");
        pipeline.calibrationStep(east, 3, 3);
        check(!pipeline.awaitingCalibrationMotion() && pipeline.calibrationPhase() == 2,
                "automation progresses after delayed east movement");
        pipeline.calibrationStep(east, 4, 4);
        check(pipeline.calibrationPhase() == 3, "automation waits for the south baseline");
        pipeline.calibrationStep(south, 5, 5);
        check(pipeline.calibrationPhase() == 4 && scale.isReady() && scale.pixelsPerSqmX() == 12 && scale.pixelsPerSqmY() == 12,
                "scene calibration uses world scroll even when the minimap is outside the crop");
        check(pipeline.acceptFrame(east, 6).accepted && pipeline.playerY() == -1,
                "scene scroll feeds the same SQM tracker after calibration");
    }

    private static void sceneConsensusOnRepeatedFloor() {
        int width = 2400, height = 1080;
        MinimapRegion.Crop before = MinimapRegion.isolateScene(width, height,
                (x, y) -> streetPixel(x, y, true));
        MinimapRegion.Crop after = MinimapRegion.isolateScene(width, height,
                (x, y) -> y < 270 ? streetPixel(x, y, true) : streetPixel(x + 88, y, true));
        MinimapMotionEstimator.Estimate movement = MinimapMotionEstimator.estimate(before, after);
        check(movement.valid && movement.mapDxPixels == -11 && movement.mapDyPixels == 0,
                "distributed scenery resolves repeated floor and ignores a stationary toolbar: " + movement.valid + " " + movement.mapDxPixels + "," + movement.mapDyPixels);
        for (int shift = 65; shift <= 119; shift++) {
            final int sourceShift = shift;
            MinimapRegion.Crop fractional = MinimapRegion.isolateScene(width, height,
                    (x, y) -> y < 270 ? streetPixel(x, y, true) : streetPixel(x + sourceShift, y, true));
            MinimapMotionEstimator.Estimate fractionalMotion = MinimapMotionEstimator.estimate(before, fractional);
            check(fractionalMotion.valid
                            && Math.abs(fractionalMotion.mapDxPixels + shift / 8.0) <= 1
                            && fractionalMotion.mapDyPixels == 0,
                    "scene motion remains measurable at " + shift + " source pixels");
        }
        MinimapRegion.Crop repeated = MinimapRegion.isolateScene(width, height,
                (x, y) -> streetPixel(x, y, false));
        MinimapRegion.Crop repeatedShift = MinimapRegion.isolateScene(width, height,
                (x, y) -> streetPixel(x + 88, y, false));
        check(!MinimapMotionEstimator.estimate(repeated, repeatedShift).valid,
                "purely periodic scenery cannot assert a unique step");
    }

    private static int streetPixel(int x, int y, boolean landmarks) {
        int floor = (x % 64 < 16 || y % 64 < 16) ? 75 : 120;
        if (!landmarks || y < 270) return floor;
        int band = y / 320;
        int column = x / 432;
        if (x % 432 < 300 && y % 320 < 245) {
            int detail = ((x / 20) * 31 ^ (y / 24) * 67 ^ column * 71 ^ band * 101) & 127;
            return 30 + detail;
        }
        return floor;
    }

    private static MinimapRegion.Crop shiftedCrop(byte[] texture, int width, int height,
                                                  int left, int up) {
        byte[] shifted = new byte[texture.length];
        for (int y = 0; y < height - up; y++) {
            System.arraycopy(texture, (y + up) * width + left, shifted, y * width, width - left);
        }
        return MinimapRegion.isolate(shifted, width, height);
    }

    private static void routeRehearsal() {
        RouteRehearsal rehearsal = new RouteRehearsal(8, 8);
        AStarPlanner.Cell a = new AStarPlanner.Cell(2, 2);
        AStarPlanner.Cell b = new AStarPlanner.Cell(3, 2);
        AStarPlanner.Cell c = new AStarPlanner.Cell(3, 3);
        rehearsal.toggleRecording(a);
        rehearsal.observe(c, 1, 0);
        check(rehearsal.status().contains("salto"), "unobserved intervening cells abort the trace");

        rehearsal.toggleRecording(a);
        rehearsal.observe(b, 1, 100);
        rehearsal.markStand(b);
        rehearsal.observe(c, 1, 200);
        try {
            java.io.ByteArrayOutputStream saved = new java.io.ByteArrayOutputStream();
            check(rehearsal.writeTrace(new java.io.DataOutputStream(saved)),
                    "a route checkpoint can save a marked Stand during tracing");
            RouteRehearsal restored = new RouteRehearsal(8, 8);
            restored.readTrace(new java.io.DataInputStream(
                    new java.io.ByteArrayInputStream(saved.toByteArray())));
            restored.simulate(a);
            restored.observe(a, 1, 210);
            restored.observe(b, 1, 230);
            check(restored.status().contains("Stand alcançado"),
                    "reopening restores the Stand at the same SQM");
        } catch (java.io.IOException error) {
            throw new AssertionError("Saved Stand round trip failed", error);
        }
        rehearsal.observe(null, 0, 250);
        check(rehearsal.status().contains("pausado"), "a missing frame pauses the trace");
        rehearsal.simulate(null);
        check(rehearsal.status().contains("Rota salva"), "simulation retains confirmed cells while position is lost");
        rehearsal.simulate(c);
        check(rehearsal.status().contains("retorno"), "simulation begins with the known path back to the route");
        rehearsal.simulate(c);
        rehearsal.simulate(a);
        rehearsal.observe(a, 1, 300);
        check(rehearsal.status().contains("leste"), "first instruction follows the walked grid");
        rehearsal.observe(null, 0, 500);
        check(rehearsal.status().contains("incerta"), "localization loss suspends the simulation");
        rehearsal.observe(b, 1, 700);
        check(rehearsal.status().contains("Stand alcançado"), "manual Stand splits the route into segments");
        rehearsal.observe(b, 1, 900);
        check(rehearsal.status().contains("sul"), "simulation resumes with the next segment");
        rehearsal.observe(c, 1, 1000);
        check(rehearsal.status().contains("concluída"), "final observed cell completes the simulation");

        rehearsal.reset();
        rehearsal.simulate(a);
        check(rehearsal.status().contains("Trace"), "reset discards rehearsal data tied to the previous map");
    }

    private static void movementFeedback() {
        GridMap map = map(6, 6);
        NavigationEngine engine = new NavigationEngine(route());
        AStarPlanner.Cell start = new AStarPlanner.Cell(0, 2);
        AStarPlanner.Cell blocked = new AStarPlanner.Cell(1, 2);
        check(blocked.equals(engine.updateWithFeedback(map, start, 1, 10, 0).nextCell),
                "feedback starts with the next adjacent waypoint");
        engine.stepDispatched(start, blocked, 10, 0);
        check(!engine.updateWithFeedback(map, start, 1, 10, 500).mayMove(),
                "the frame used for dispatch cannot confirm a blocked step");
        check(!engine.updateWithFeedback(map, start, 1, 11, 80).mayMove(),
                "duplicate commands are withheld while the game responds");
        check(!engine.updateWithFeedback(map, null, 0, 12, 200).mayMove(),
                "no dispatch during lost localization");
        check(!engine.updateWithFeedback(map, start, 1, 13, 800).mayMove()
                        && map.isWalkable(1, 2, 800),
                "unobserved time cannot count as evidence of a blockage");
        NavigationEngine.Decision detour = engine.updateWithFeedback(map, start, 1, 14, 1250);
        check(detour.state == NavigationEngine.State.DETOUR && detour.mayMove()
                        && !blocked.equals(detour.nextCell) && !map.isWalkable(1, 2, 1250),
                "an observed failed step triggers a temporary detour");
        check(map.isWalkable(1, 2, 2750), "the failed step does not erase mapped terrain");

        NavigationEngine interrupted = new NavigationEngine(route());
        interrupted.updateWithFeedback(map, start, 1, 1_000_000_000L, 3000);
        interrupted.stepDispatched(start, blocked, 1_000_000_000L, 3000);
        check(!interrupted.updateWithFeedback(map, start, 1, 1_700_000_000L, 3700).mayMove()
                        && map.isWalkable(1, 2, 3700),
                "a gap without any captured frames cannot be classified as a blocked step");
        check(new AStarPlanner.Cell(2, 2).equals(
                interrupted.updateWithFeedback(map, blocked, 1, 1_780_000_000L, 3780).nextCell),
                "movement confirmed after a gap still advances immediately");

        NavigationEngine slowCapture = new NavigationEngine(route());
        slowCapture.updateWithFeedback(map, start, 1, 1_000_000_000L, 3000);
        slowCapture.stepDispatched(start, blocked, 1_000_000_000L, 3000);
        check(!slowCapture.updateWithFeedback(map, start, 1, 1_600_000_000L, 3600).mayMove(),
                "the first delayed frame alone cannot classify a failed step");
        NavigationEngine.Decision slowDetour =
                slowCapture.updateWithFeedback(map, start, 1, 2_200_000_000L, 4200);
        check(slowDetour.mayMove() && !blocked.equals(slowDetour.nextCell),
                "repeated fresh stationary frames trigger a detour even at low capture rates");
        map.clearTemporary(blocked.x, blocked.y);

        NavigationEngine direct = new NavigationEngine(route());
        direct.updateWithFeedback(map, start, 1, 20, 3000);
        direct.stepDispatched(start, blocked, 20, 3000);
        check(new AStarPlanner.Cell(2, 2).equals(
                direct.updateWithFeedback(map, blocked, 1, 21, 3080).nextCell),
                "a successful step can issue the next command on the first fresh frame");
    }

    private static void autonomousRouteSegments() {
        RouteRehearsal route = new RouteRehearsal(8, 8);
        AStarPlanner.Cell start = new AStarPlanner.Cell(2, 2);
        AStarPlanner.Cell stand = new AStarPlanner.Cell(3, 2);
        AStarPlanner.Cell end = new AStarPlanner.Cell(3, 3);
        GridMap exploration = new GridMap(8, 8);
        exploration.setTerrain(start.x, start.y, GridMap.FREE);
        AStarPlanner.Cell unvisited = new AStarPlanner.Cell(0, 2);
        NavigationEngine navigator = new NavigationEngine(Arrays.asList(start, stand), true);
        NavigationEngine.Decision first = navigator.updateWithFeedback(exploration, unvisited, 1, 1, 0);
        check(new AStarPlanner.Cell(1, 2).equals(first.nextCell), "exploration first tries toward the route");
        navigator.stepDispatched(unvisited, first.nextCell, 1, 0);
        check(!navigator.updateWithFeedback(exploration, unvisited, 1, 2, 200).mayMove(),
                "the bot waits for visual feedback before sending another step");
        NavigationEngine.Decision alternate = navigator.updateWithFeedback(exploration, unvisited, 1, 3, 500);
        check(alternate.mayMove() && !first.nextCell.equals(alternate.nextCell)
                        && exploration.terrain(1, 2) == GridMap.UNKNOWN,
                "failed exploration tries a different direction without marking the cell walkable");
        route.toggleRecording(start);
        route.observe(stand, 1, 100);
        route.markStand(stand);
        route.observe(end, 1, 200);
        route.toggleRecording(end);
        AStarPlanner.Cell outside = new AStarPlanner.Cell(start.x - 1, start.y);
        check(route.startDriving(outside), "driving can start from an unvisited cell");
        java.util.List<Integer> recovery = new java.util.ArrayList<>();
        route.drive(outside, 1, 1, 10, recovery::add);
        route.drive(start, 1, 2, 20, recovery::add);
        check(recovery.equals(Arrays.asList(1, 1)),
                "the bot confirms its return from unknown terrain and then follows the route");
        route.stopDriving();
        check(route.startDriving(end), "autonomous traversal can return from the last traced cell");
        java.util.List<Integer> approach = new java.util.ArrayList<>();
        route.drive(end, 1, 1, 10, approach::add);
        route.drive(stand, 1, 2, 20, approach::add);
        route.drive(start, 1, 3, 30, approach::add);
        route.drive(start, 1, 4, 40, approach::add);
        check(approach.equals(Arrays.asList(0, 3, 1)),
                "the bot walks back north and west, then resumes the route east");
        route.stopDriving();
        check(route.startDriving(start), "the bot can also start on the first cell");
        java.util.List<Integer> commands = new java.util.ArrayList<>();
        route.drive(start, 1, 1, 300, commands::add);
        route.drive(start, 1, 1, 340, commands::add);
        check(commands.equals(Arrays.asList(1)), "the same frame cannot send a duplicate east tap");
        route.drive(stand, 1, 2, 380, commands::add);
        route.drive(stand, 1, 3, 460, commands::add);
        check(commands.equals(Arrays.asList(1, 2)), "a Stand advances automatically to the south segment");
        check(!route.drive(end, 1, 4, 540, commands::add) && route.status().contains("concluída"),
                "observed arrival completes the route without additional taps");
        check(route.startDriving(start), "a completed trace can be started again");
        java.util.List<Integer> standRecovery = new java.util.ArrayList<>();
        route.drive(start, 1, 1, 10, standRecovery::add);
        route.drive(stand, 1, 2, 20, standRecovery::add);
        route.drive(stand, 1, 3, 30, standRecovery::add);
        route.drive(new AStarPlanner.Cell(4, 2), 1, 4, 40, standRecovery::add);
        route.drive(stand, 1, 5, 50, standRecovery::add);
        check(standRecovery.equals(Arrays.asList(1, 2, 3, 2)),
                "after a displacement the bot returns west to the last Stand and resumes south");
        route.stopDriving();
        RouteRehearsal gotoStand = new RouteRehearsal(8, 8);
        AStarPlanner.Cell nearestStand = new AStarPlanner.Cell(4, 3);
        AStarPlanner.Cell afterNearest = new AStarPlanner.Cell(4, 4);
        gotoStand.toggleRecording(start);
        gotoStand.observe(stand, 1, 0);
        gotoStand.markStand(stand);
        gotoStand.observe(end, 1, 0);
        gotoStand.observe(nearestStand, 1, 0);
        gotoStand.markStand(nearestStand);
        gotoStand.observe(afterNearest, 1, 0);
        check(gotoStand.startDriving(start), "the route with two stops starts at its origin");
        java.util.List<Integer> gotoCommands = new java.util.ArrayList<>();
        gotoStand.drive(start, 1, 1, 10, gotoCommands::add);
        gotoStand.drive(stand, 1, 2, 20, gotoCommands::add);
        gotoStand.drive(stand, 1, 3, 30, gotoCommands::add);
        gotoStand.drive(afterNearest, 1, 4, 40, gotoCommands::add);
        gotoStand.drive(nearestStand, 1, 5, 50, gotoCommands::add);
        check(gotoCommands.equals(Arrays.asList(1, 2, 0, 2)),
                "a deviation selects the nearer marked Stand, reaches it, then resumes its segment");
        check(route.startDriving(start), "a stopped trace can be started again");
        route.drive(start, 1, 10, 600, commands::add);
        int dispatched = commands.size();
        check(route.drive(null, 0, 11, 12599, commands::add),
                "localization can recover within the no-progress window");
        check(!route.drive(null, 0, 11, 12600, commands::add)
                        && route.status().contains("12 segundos") && commands.size() == dispatched,
                "unrecoverable localization ends the run even if fresh frames stop");
    }

    private static void autonomousDetourRejoinsPendingWaypoint() {
        RouteRehearsal route = new RouteRehearsal(8, 8);
        AStarPlanner.Cell a = new AStarPlanner.Cell(2, 2);
        AStarPlanner.Cell b = new AStarPlanner.Cell(3, 2);
        AStarPlanner.Cell c = new AStarPlanner.Cell(4, 2);
        AStarPlanner.Cell d = new AStarPlanner.Cell(4, 3);
        AStarPlanner.Cell e = new AStarPlanner.Cell(3, 3);
        AStarPlanner.Cell f = new AStarPlanner.Cell(2, 3);
        route.toggleRecording(a);
        for (AStarPlanner.Cell cell : Arrays.asList(b, c, d, e, f)) {
            route.observe(cell, 1, 0);
        }
        route.toggleRecording(f);
        check(route.startDriving(a), "the traced circuit starts at its origin");
        java.util.List<Integer> commands = new java.util.ArrayList<>();
        route.drive(a, 1, 1, 0, commands::add);
        for (int i = 1; i <= 6; i++) {
            route.drive(a, 1, 1 + i * 80_000_000L, i * 80L, commands::add);
        }
        check(commands.equals(Arrays.asList(1, 2)),
                "a blocked east step dispatches a south detour over walked terrain");
        AStarPlanner.Cell[] observations = {f, e, d, c, d, e, f};
        for (int i = 0; i < observations.length; i++) {
            int time = 560 + 80 * i;
            route.drive(observations[i], 1, time * 1_000_000L + 1, time, commands::add);
        }
        check(commands.equals(Arrays.asList(1, 2, 1, 1, 0, 2, 3, 3))
                        && route.status().contains("concluída"),
                "crossing later waypoints during the detour does not skip the pending rejoin");
    }

    private static void repeatedSqmRoute() {
        RouteRehearsal route = new RouteRehearsal(8, 8);
        AStarPlanner.Cell start = new AStarPlanner.Cell(2, 2);
        AStarPlanner.Cell end = new AStarPlanner.Cell(3, 2);
        route.toggleRecording(start);
        route.observe(end, 1, 0);
        route.toggleRecording(end);
        check(route.startDriving(start, true), "a repeated SQM route starts");
        java.util.List<Integer> commands = new java.util.ArrayList<>();
        route.drive(start, 1, 1, 0, commands::add);
        check(route.drive(end, 1, 2, 100, commands::add), "the last cell does not stop the loop");
        route.drive(end, 1, 2, 140, commands::add);
        check(commands.equals(Arrays.asList(1)), "loop transition waits for a new capture frame");
        route.drive(end, 1, 3, 180, commands::add);
        check(route.drive(null, 0, 4, 13000, commands::add)
                        && commands.equals(Arrays.asList(1, 3)),
                "the loop stays armed through lost localization without dispatching movement");
        route.drive(start, 1, 5, 13100, commands::add);
        route.drive(start, 1, 6, 13200, commands::add);
        check(commands.equals(Arrays.asList(1, 3, 1)), "the loop returns to the origin and repeats");
        route.stopDriving();
        check(!route.drive(end, 1, 7, 13300, commands::add) && commands.size() == 3,
                "manual stop prevents subsequent loop commands");
    }

    private static void capturedMinimapDrivesRoute() {
        int width = 768, height = 346;
        byte[] texture = new byte[width * height];
        new java.util.Random(193).nextBytes(texture);
        MinimapScaleCalibration scale = new MinimapScaleCalibration();
        scale.addSample(-3, 0, 1, 0, 1, 8);
        scale.addSample(0, -3, 0, 1, 1, 8);
        MinimapNavigationPipeline pipeline = new MinimapNavigationPipeline(scale, 16, 16);
        MinimapRegion.Crop origin = shiftedCrop(texture, width, height, 0, 0);
        MinimapRegion.Crop east = shiftedCrop(texture, width, height, 3, 0);
        MinimapRegion.Crop south = shiftedCrop(texture, width, height, 3, 3);
        long frame = 80_000_000L;
        pipeline.acceptFrame(origin, frame);
        pipeline.acceptFrame(origin, frame += 80_000_000L);
        try {
            java.io.ByteArrayOutputStream saved = new java.io.ByteArrayOutputStream();
            check(pipeline.writeVisualReference(new java.io.DataOutputStream(saved), 1_000_000),
                    "fixed destinations can save calibration before a trace is recorded");
            MinimapNavigationPipeline reopened =
                    new MinimapNavigationPipeline(new MinimapScaleCalibration(), 16, 16);
            reopened.readVisualReference(new java.io.DataInputStream(
                    new java.io.ByteArrayInputStream(saved.toByteArray())), 1_000_000);
            check(reopened.mapScreenPoint(2, 0, frame) == null,
                    "opening a reference does not assume that the player is at the old position");
            reopened.acceptFrame(origin, frame);
            reopened.acceptFrame(origin, frame + 80_000_000L);
            check(reopened.acceptFrame(origin, frame + 160_000_000L).accepted
                            && reopened.mapScreenPoint(2, 0, frame + 160_000_000L) != null,
                    "the fixed map destination is available after relocalizing the reopened hunt");
        } catch (java.io.IOException error) {
            throw new AssertionError("Hunt visual reference round trip failed", error);
        }
        float[] mapPoint = pipeline.mapScreenPoint(2, 0, frame);
        check(mapPoint != null && Arrays.equals(pipeline.mapCellAt(mapPoint[0], mapPoint[1], frame),
                        new int[]{2, 0}), "a map tap resolves to a fixed SQM");
        pipeline.rehearse("trace", frame);
        for (MinimapRegion.Crop crop : Arrays.asList(east, south)) {
            pipeline.acceptFrame(crop, frame += 80_000_000L);
            pipeline.updateRehearsal(frame, frame / 1_000_000L);
        }
        float[] shiftedPoint = pipeline.mapScreenPoint(2, 0, frame);
        check(shiftedPoint != null && Math.abs(shiftedPoint[0] - mapPoint[0] + 3) < .01
                        && Math.abs(shiftedPoint[1] - mapPoint[1] + 3) < .01,
                "the same SQM moves on screen as the map follows the character");
        pipeline.rehearse("trace", frame);
        try {
            java.io.ByteArrayOutputStream saved = new java.io.ByteArrayOutputStream();
            check(pipeline.writeSavedRoute(new java.io.DataOutputStream(saved)),
                    "the traced SQM route can be saved with its calibration and landmarks");
            MinimapNavigationPipeline reopened =
                    new MinimapNavigationPipeline(new MinimapScaleCalibration(), 16, 16);
            reopened.readSavedRoute(new java.io.DataInputStream(
                    new java.io.ByteArrayInputStream(saved.toByteArray())));
            check(!reopened.startDriving(frame), "a saved route cannot drive before visual localization");
            reopened.acceptFrame(origin, frame);
            reopened.acceptFrame(origin, frame + 80_000_000L);
            check(reopened.acceptFrame(origin, frame + 160_000_000L).accepted
                            && reopened.startDriving(frame + 160_000_000L),
                    "the reopened route resumes after two fresh landmark matches");
        } catch (java.io.IOException error) {
            throw new AssertionError("Saved route round trip failed", error);
        }
        pipeline.acceptFrame(east, frame += 80_000_000L);
        pipeline.acceptFrame(origin, frame += 80_000_000L);
        check(pipeline.startDriving(frame), "captured pixels trace a route and localize its origin");

        java.util.List<Integer> commands = new java.util.ArrayList<>();
        pipeline.drive(frame, frame / 1_000_000L, commands::add);
        pipeline.drive(frame + 40_000_000L, frame / 1_000_000L + 40, commands::add);
        check(commands.equals(Arrays.asList(1)), "no new capture means no duplicate directional command");
        pipeline.acceptFrame(east, frame += 80_000_000L);
        check(pipeline.drive(frame, frame / 1_000_000L, commands::add)
                        && commands.equals(Arrays.asList(1, 2)),
                "the observed eastward scroll triggers the next southward command");
        pipeline.acceptFrame(south, frame += 80_000_000L);
        check(!pipeline.drive(frame, frame / 1_000_000L, commands::add)
                        && commands.size() == 2 && pipeline.rehearsalStatus().contains("concluída"),
                "the observed final tile completes the route without another command");
    }

    private static void displacedLandmarkRecovery() {
        int w=768,h=346;
        byte[] texture=new byte[w*h];
        new java.util.Random(193).nextBytes(texture);
        MinimapScaleCalibration scale=new MinimapScaleCalibration();
        scale.addSample(-3,0,1,0,1,8);
        scale.addSample(0,-3,0,1,1,8);
        MinimapNavigationPipeline p=new MinimapNavigationPipeline(scale,16,16);
        MinimapRegion.Crop origin=shiftedCrop(texture,w,h,0,0);
        MinimapRegion.Crop east=shiftedCrop(texture,w,h,3,0);
        p.acceptFrame(origin,80_000_000L);
        p.acceptFrame(origin,160_000_000L);
        p.interruptCapture();
        check(!p.acceptFrame(east,240_000_000L).accepted,"first displaced frame cannot restore position");
        check(!p.acceptFrame(east,320_000_000L).accepted,"one landmark match is insufficient");
        check(p.acceptFrame(east,400_000_000L).accepted && p.playerX()==1 && p.playerY()==0,
                "two displaced landmark matches recover XY without returning to origin");
    }

    private static void offRouteReturnsToStand() {
        GridMap map = map(6, 6);
        NavigationEngine engine = new NavigationEngine(route());
        AStarPlanner.Cell stand = new AStarPlanner.Cell(0, 2);
        AStarPlanner.Cell first = new AStarPlanner.Cell(1, 2);
        AStarPlanner.Cell second = new AStarPlanner.Cell(2, 2);
        AStarPlanner.Cell drift = new AStarPlanner.Cell(1, 3);
        engine.updateWithFeedback(map, stand, 1, 1, 100);
        engine.stepDispatched(stand, first, 1, 100);
        engine.updateWithFeedback(map, first, 1, 2, 180);
        engine.stepDispatched(first, second, 2, 180);
        NavigationEngine.Decision returning = engine.updateWithFeedback(map, drift, 1, 3, 260);
        check(returning.state == NavigationEngine.State.RETURNING_TO_STAND && returning.mayMove(),
                "unexpected displacement triggers an automatic return to the segment's Stand");
        engine.stepDispatched(drift, returning.nextCell, 3, 260);
        NavigationEngine.Decision home = engine.updateWithFeedback(map, returning.nextCell, 1, 4, 340);
        check(stand.equals(home.nextCell), "the return keeps targeting the Stand");
        engine.stepDispatched(returning.nextCell, stand, 4, 340);
        NavigationEngine.Decision resumed = engine.updateWithFeedback(map, stand, 1, 5, 420);
        check(resumed.mayMove() && first.equals(resumed.nextCell),
                "observed arrival at the Stand resumes the original segment automatically");
    }

    private static void check(boolean value,String message) {
        assertions++; if(!value) throw new AssertionError(message);
    }
}
