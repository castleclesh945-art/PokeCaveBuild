import cv2
import numpy as np

def count_matches(scene, template, threshold=.86):
    if scene is None or template is None:
        return None
    h,w=template.shape[:2]
    if min(h,w)<5 or h>scene.shape[0] or w>scene.shape[1] or np.std(template)<5:
        return None
    scores=cv2.matchTemplate(scene,template,cv2.TM_CCOEFF_NORMED)
    count=0
    while True:
        _,score,_,(x,y)=cv2.minMaxLoc(scores)
        if not np.isfinite(score) or score<threshold:
            break
        count+=1
        scores[max(0,y-h+1):y+h,max(0,x-w+1):x+w]=-1
    return count
