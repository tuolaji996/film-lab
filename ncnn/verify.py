"""Compare GPU SRMD against the upstream software-Vulkan executable."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
import cv2
import numpy as np
from gpu_superres import restore, close, _ROOT

def source(w,h):
    y,x=np.indices((h,w))
    return np.stack([(x*11+y*2)%256, (x^y)%256, 170+80*np.sin(x/4.)],axis=-1).astype('uint8')


if __name__=='__main__':
    vendor=_ROOT/'srmd-ncnn-vulkan-20220728-ubuntu'
    small=source(64,36)
    with TemporaryDirectory() as tmp:
        src,dst=Path(tmp)/'input.png',Path(tmp)/'reference.png'
        assert cv2.imwrite(str(src),small)
        env=dict(os.environ,VK_DRIVER_FILES='/usr/share/vulkan/icd.d/lvp_icd.json')
        subprocess.run([str(vendor/'srmd-ncnn-vulkan'),'-i',str(src),'-o',str(dst),
                        '-n','2','-s','3','-j','1:1:1'],check=True,timeout=90,cwd=vendor,env=env)
        reference=cv2.imread(str(dst))
    actual=restore([small],(192,108))[0]
    mae=float(cv2.absdiff(reference,actual).mean())
    print('3x software reference mean absolute difference:',mae)
    assert mae<3.0
    base=source(640,360)
    for factor in [3,2,4]:
        size=(640*factor,360*factor)
        result=restore([base],size)[0]
        assert result.shape==(size[1],size[0],3) and result.std()>40
        t=time.monotonic()
        for i in range(10):
            again=restore([np.roll(base,i,axis=1)],size)[0]
            if not i:
                assert np.array_equal(result,again)
        print(f'{factor}x SRMD warm throughput: {10/(time.monotonic()-t):.2f} fps')
    close()
