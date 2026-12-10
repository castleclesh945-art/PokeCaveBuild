package com.bielhazzard.mobile.nav;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * Lightweight local block-matching motion estimator for consecutive grayscale frames.
 * Frames must have identical dimensions and contain 8-bit grayscale samples.
 * Output is global screen-scene translation, not player coordinates or world position.
 */
public final class BlockMotionEstimator {
    private BlockMotionEstimator() {}

    public static Estimate estimate(byte[] previous, byte[] current, int width, int height,
                                    int blockSize, int searchRadius) {
        if(previous==null || current==null || width<=0 || height<=0
                || (long)width*height!=previous.length || previous.length!=current.length
                || blockSize<4 || searchRadius<1 || searchRadius>16
                || width<blockSize+2*searchRadius || height<blockSize+2*searchRadius)
            throw new IllegalArgumentException("Invalid frame or estimator dimensions");
        ArrayList<Integer> dxs=new ArrayList<>(), dys=new ArrayList<>();
        ArrayList<Double> errors=new ArrayList<>();
        ArrayList<Integer> blockXs=new ArrayList<>(), blockYs=new ArrayList<>();
        int stride=Math.max(blockSize, blockSize*2);
        for(int y=searchRadius;y+blockSize+searchRadius<height;y+=stride) {
            for(int x=searchRadius;x+blockSize+searchRadius<width;x+=stride) {
                int texture=texture(previous,width,x,y,blockSize);
                if(texture<8) continue;
                long best= Long.MAX_VALUE, second=Long.MAX_VALUE; int bestX=0,bestY=0;
                for(int oy=-searchRadius;oy<=searchRadius;oy++) {
                    for(int ox=-searchRadius;ox<=searchRadius;ox++) {
                        long error=sad(previous,current,width,x,y,ox,oy,blockSize);
                        if(error<best) { second=best; best=error; bestX=ox; bestY=oy; }
                        else if(error<second) second=error;
                    }
                }
                double normalized=best/(double)(blockSize*blockSize);
                if(normalized>34 || second-best<blockSize*blockSize*0.35) continue;
                dxs.add(bestX); dys.add(bestY); errors.add(normalized);
                blockXs.add(x + blockSize / 2); blockYs.add(y + blockSize / 2);
            }
        }
        if(dxs.size()<3) return Estimate.invalid(dxs.size());
        int dx=median(dxs), dy=median(dys), inliers=0;
        int minInlierX=Integer.MAX_VALUE, maxInlierX=Integer.MIN_VALUE;
        int minInlierY=Integer.MAX_VALUE, maxInlierY=Integer.MIN_VALUE;
        // A best match pinned to the search-window edge is ambiguous: the
        // real displacement may be larger than the search radius. Fail closed
        // instead of treating a clipped vector as a trustworthy movement.
        if(Math.abs(dx)>=searchRadius || Math.abs(dy)>=searchRadius)
            return Estimate.invalid(dxs.size());
        double errorSum=0;
        for(int i=0;i<dxs.size();i++) {
            if(Math.abs(dxs.get(i)-dx)<=1 && Math.abs(dys.get(i)-dy)<=1) {
                inliers++; errorSum+=errors.get(i);
                minInlierX=Math.min(minInlierX,blockXs.get(i));
                maxInlierX=Math.max(maxInlierX,blockXs.get(i));
                minInlierY=Math.min(minInlierY,blockYs.get(i));
                maxInlierY=Math.max(maxInlierY,blockYs.get(i));
            }
        }
        double confidence=inliers/(double)dxs.size();
        // Local animations can create a convincing match in one corner. Require
        // inlier blocks to cover both axes before accepting global map motion.
        int requiredSpan=Math.max(blockSize * 2, Math.min(width, height) / 2);
        boolean spatiallyDistributed = maxInlierX-minInlierX >= requiredSpan
                && maxInlierY-minInlierY >= requiredSpan;
        if(inliers<3 || confidence<0.45 || !spatiallyDistributed)
            return Estimate.invalid(dxs.size());
        return new Estimate(true,dx,dy,confidence,errorSum/inliers,dxs.size());
    }

    private static long sad(byte[] a,byte[] b,int width,int x,int y,int dx,int dy,int size) {
        // Remove each block's mean luminance before comparison. This makes
        // matching resilient to global brightness/contrast shifts while
        // preserving the spatial texture used to estimate translation.
        long sumA=0, sumB=0;
        int count=size*size;
        for(int row=0;row<size;row++) {
            int ai=(y+row)*width+x, bi=(y+dy+row)*width+x+dx;
            for(int col=0;col<size;col++) {
                sumA+=a[ai+col]&255;
                sumB+=b[bi+col]&255;
            }
        }
        long sum=0;
        for(int row=0;row<size;row++) {
            int ai=(y+row)*width+x, bi=(y+dy+row)*width+x+dx;
            for(int col=0;col<size;col++) {
                long centeredA=(a[ai+col]&255L)*count-sumA;
                long centeredB=(b[bi+col]&255L)*count-sumB;
                sum+=Math.abs(centeredA-centeredB);
            }
        }
        return sum/count;
    }
    private static int texture(byte[] frame,int width,int x,int y,int size) {
        int min=255,max=0;
        for(int row=0;row<size;row+=2) for(int col=0;col<size;col+=2) {
            int value=frame[(y+row)*width+x+col]&255;
            min=Math.min(min,value); max=Math.max(max,value);
        }
        return max-min;
    }
    private static int median(List<Integer> values) {
        ArrayList<Integer> sorted=new ArrayList<>(values);
        Collections.sort(sorted);
        return sorted.get(sorted.size()/2);
    }

    public static final class Estimate {
        public final boolean valid;
        public final int dx,dy,matchedBlocks;
        public final double confidence,meanError;
        private Estimate(boolean valid,int dx,int dy,double confidence,double meanError,int matchedBlocks) {
            this.valid=valid; this.dx=dx; this.dy=dy; this.confidence=confidence;
            this.meanError=meanError; this.matchedBlocks=matchedBlocks;
        }
        static Estimate invalid(int count) { return new Estimate(false,0,0,0,Double.POSITIVE_INFINITY,count); }
    }
}
