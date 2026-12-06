"""Project marked glTF-world points into calibrated, undistorted reference images."""
import math
from pydantic import BaseModel, ConfigDict, Field, model_validator

class Calibration(BaseModel):
    model_config = ConfigDict(extra='forbid')
    coordinates: str = 'gltf_world_to_opencv_camera'
    width: int = Field(gt=0, le=50000)
    height: int = Field(gt=0, le=50000)
    fx: float = Field(gt=0, allow_inf_nan=False)
    fy: float = Field(gt=0, allow_inf_nan=False)
    cx: float = Field(allow_inf_nan=False)
    cy: float = Field(allow_inf_nan=False)
    world_to_camera: list[list[float]]

    @model_validator(mode='after')
    def valid(self):
        if self.coordinates != 'gltf_world_to_opencv_camera':
            raise ValueError('需要 glTF 世界坐标到 OpenCV 相机坐标的矩阵')
        m=self.world_to_camera
        if len(m)!=4 or any(len(r)!=4 or any(not math.isfinite(v) for v in r) for r in m):
            raise ValueError('相机矩阵必须是有限数值的 4×4 矩阵')
        if any(abs(m[3][i]-[0,0,0,1][i])>1e-5 for i in range(4)):
            raise ValueError('相机矩阵最后一行需为 [0,0,0,1]')
        for i in range(3):
            for j in range(3):
                if abs(sum(m[i][k]*m[j][k] for k in range(3))-(1 if i==j else 0))>1e-3:
                    raise ValueError('相机旋转矩阵需正交，坐标缩放应事先配准')
        return self

def locate(references, samples):
    if len(samples)>256:
        raise ValueError('最多支持 256 个空间采样点')
    points=[]
    for sample in samples:
        p=sample.get('point') if isinstance(sample,dict) else None
        if not isinstance(p,list) or len(p)!=3 or any(type(v) not in (float,int) or not math.isfinite(v) for v in p):
            raise ValueError('采样点必须为有限 XYZ 坐标')
        points.append(p)
    matches=[]
    for ref in references:
        if not ref.get('calibration'):
            continue
        c=Calibration.model_validate(ref['calibration']); uv=[]
        for p in points:
            q=[sum(c.world_to_camera[i][j]*p[j] for j in range(3))+c.world_to_camera[i][3] for i in range(3)]
            if q[2]<=1e-6:continue
            u,v=c.fx*q[0]/q[2]+c.cx,c.fy*q[1]/q[2]+c.cy
            if 0<=u<c.width and 0<=v<c.height:uv.append([u/c.width,v/c.height])
        if uv:
            matches.append({'reference_id':ref['id'],'name':ref['name'],'path':ref['path'],
                'bbox':[max(0,min(p[0] for p in uv)-.015),max(0,min(p[1] for p in uv)-.015),
                        min(1,max(p[0] for p in uv)+.015),min(1,max(p[1] for p in uv)+.015)],
                'sample_count':len(uv),'coverage':len(uv)/len(points),
                'method':'calibrated_projection','occlusion_checked':False})
    matches.sort(key=lambda m:m['coverage'],reverse=True)
    return {'matches':matches,'status':'projected' if matches else ('missing_calibration' if not any(r.get('calibration') for r in references) else 'no_projected_samples'),
            'note':'相机投影候选区域；未验证遮挡或标定精度，不代表精确可见区域。'}
