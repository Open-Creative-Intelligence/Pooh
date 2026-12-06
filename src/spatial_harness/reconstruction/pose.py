"""Optional pose detector; lift visible joints with aligned reconstructed depth.

MediaPipe world landmarks are hip-local and are NOT used as scene coordinates.
Surface-depth joints are estimates, not anatomical joint-center ground truth.
"""
import numpy as np


class PoseEstimator:
    def __init__(self,checkpoint):
        import mediapipe as mp
        self.mp=mp
        options=mp.tasks.vision.PoseLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(checkpoint)),
            running_mode=mp.tasks.vision.RunningMode.IMAGE,num_poses=1,
            min_pose_detection_confidence=.6,min_pose_presence_confidence=.6)
        self.detector=mp.tasks.vision.PoseLandmarker.create_from_options(options)

    def close(self):self.detector.close()

    def estimate(self,rgb,mask,world_points,valid):
        y,x=np.where(mask)
        if len(x)<10:return None
        h,w=mask.shape;x0=max(0,int(x.min())-8);x1=min(w,int(x.max())+9);y0=max(0,int(y.min())-8);y1=min(h,int(y.max())+9)
        image=self.mp.Image(image_format=self.mp.ImageFormat.SRGB,data=np.ascontiguousarray(rgb[y0:y1,x0:x1]))
        result=self.detector.detect(image)
        if not result.pose_landmarks:return None
        landmarks=result.pose_landmarks[0];joints=[];scores=[]
        for lm in landmarks:
            px=int(round(x0+lm.x*(x1-x0)));py=int(round(y0+lm.y*(y1-y0)))
            confidence=min(float(lm.visibility),float(lm.presence));scores.append(confidence)
            if confidence<.6 or not 0<=px<w or not 0<=py<h:joints.append(None);continue
            ya,yb=max(0,py-2),min(h,py+3);xa,xb=max(0,px-2),min(w,px+3)
            good=mask[ya:yb,xa:xb]&valid[ya:yb,xa:xb]
            p=world_points[ya:yb,xa:xb][good]
            joints.append(np.median(p,axis=0).tolist() if len(p)>=3 else None)
        return {'schema':'spatial-pose-v1','joints':[j if j is not None else [None,None,None] for j in joints],'visibility':scores,'motion_verified':False,
                'coordinates':'shared glTF-compatible world','method':'mediapipe_2d_plus_masked_surface_depth',
                'warning':'Visible surface depth approximates joint positions. Missing joints remain null; no inferred walking cycle.'}
