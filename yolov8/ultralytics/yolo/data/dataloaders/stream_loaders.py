# Ultralytics YOLO ðŸš€, GPL-3.0 license
import glob
import math
import os
from pathlib import Path
from threading import Thread
from urllib.parse import urlparse
import time

import cv2
import numpy as np
import torch
from PIL import Image

from ultralytics.yolo.data.augment import LetterBox
from ultralytics.yolo.data.utils import IMG_FORMATS, VID_FORMATS
from ultralytics.yolo.utils import LOGGER, ops, is_colab, is_kaggle
from ultralytics.yolo.utils.checks import check_requirements


class LoadStreams:
    """Simplified RTSP/Webcam loader"""
    def __init__(self, sources='file.streams', imgsz=640, stride=32, auto=True, transforms=None, vid_stride=1):
        torch.backends.cudnn.benchmark = True
        self.mode = 'stream'
        self.imgsz = imgsz
        self.stride = stride
        self.vid_stride = vid_stride
        self.transforms = transforms

        sources = Path(sources).read_text().rsplit() if os.path.isfile(sources) else [sources]
        self.sources = [ops.clean_str(x) for x in sources]
        n = len(sources)
        self.imgs, self.fps, self.frames, self.threads = [None]*n, [0]*n, [0]*n, [None]*n

        for i, s in enumerate(sources):
            st = f'{i+1}/{n}: {s}... '
            s = eval(s) if s.isnumeric() else s

            if urlparse(s).hostname in ('www.youtube.com', 'youtube.com', 'youtu.be'):
                check_requirements(('pafy', 'youtube_dl==2020.12.2'))
                import pafy
                s = pafy.new(s).getbest(preftype="mp4").url

            if s == 0:
                assert not is_colab(), '--source 0 webcam unsupported on Colab.'
                assert not is_kaggle(), '--source 0 webcam unsupported on Kaggle.'

            cap = cv2.VideoCapture(s)
            assert cap.isOpened(), f'{st}Failed to open {s}'

            w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            fps = cap.get(cv2.CAP_PROP_FPS)
            self.frames[i] = max(int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), 0) or float('inf')
            self.fps[i] = max((fps if math.isfinite(fps) else 0) % 100, 0) or 30

            _, self.imgs[i] = cap.read()  # first frame
            self.threads[i] = Thread(target=self.update, args=(i, cap, s), daemon=True)
            LOGGER.info(f"{st} Success ({self.frames[i]} frames {w}x{h} at {self.fps[i]:.2f} FPS)")
            self.threads[i].start()

        LOGGER.info('')
        s = np.stack([LetterBox(imgsz, auto, stride=stride)(image=x).shape for x in self.imgs])
        self.rect = np.unique(s, axis=0).shape[0] == 1
        self.auto = auto and self.rect
        if not self.rect:
            LOGGER.warning('WARNING âš ï¸ Stream shapes differ. For optimal performance supply similarly-shaped streams.')

    def update(self, i, cap, stream):
        """Continuously read frames"""
        n, f = 0, self.frames[i]
        while cap.isOpened() and n < f:
            n += 1
            cap.grab()
            if n % self.vid_stride == 0:
                success, im = cap.retrieve()
                self.imgs[i] = im if success else np.zeros_like(self.imgs[i])
                if not success:
                    LOGGER.warning('Stream unresponsive, using blank frame.')
                    cap.open(stream)
            cv2.waitKey(1)

    def __iter__(self):
        self.count = -1
        return self

    def __next__(self):
        self.count += 1
        if not all(x.is_alive() for x in self.threads) or cv2.waitKey(1) == ord('q'):
            cv2.destroyAllWindows()
            raise StopIteration

        im0 = self.imgs.copy()
        if self.transforms:
            im = np.stack([self.transforms(x) for x in im0])
        else:
            im = np.stack([LetterBox(self.imgsz, self.auto, stride=self.stride)(image=x) for x in im0])
            im = im[..., ::-1].transpose((0, 3, 1, 2))  # BGR to RGB
            im = np.ascontiguousarray(im)

        return self.sources, im, im0, None, '', None

    def __len__(self):
        return len(self.sources)


class LoadImages:
    """Image/Video loader"""
    def __init__(self, path, imgsz=640, stride=32, auto=True, transforms=None, vid_stride=1):
        if isinstance(path, str) and Path(path).suffix == ".txt":
            path = Path(path).read_text().rsplit()

        files = []
        for p in sorted(path) if isinstance(path, (list, tuple)) else [path]:
            p = str(Path(p).resolve())
            if '*' in p:
                files.extend(sorted(glob.glob(p, recursive=True)))
            elif os.path.isdir(p):
                files.extend(sorted(glob.glob(os.path.join(p, '*.*'))))
            elif os.path.isfile(p):
                files.append(p)
            else:
                raise FileNotFoundError(f'{p} does not exist')

        self.img_files = [x for x in files if x.split('.')[-1].lower() in IMG_FORMATS]
        self.vid_files = [x for x in files if x.split('.')[-1].lower() in VID_FORMATS]

        self.files = self.img_files + self.vid_files
        self.video_flag = [False]*len(self.img_files) + [True]*len(self.vid_files)
        self.imgsz = imgsz
        self.stride = stride
        self.transforms = transforms
        self.auto = auto
        self.vid_stride = vid_stride
        self.count = 0
        self.cap = None
        if any(self.vid_files):
            self._new_video(self.vid_files[0])

    def _new_video(self, path):
        self.cap = cv2.VideoCapture(path)
        self.frames = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT)/self.vid_stride)
        self.frame = 0

    def __iter__(self):
        self.count = 0
        return self

    def __next__(self):
        if self.count == len(self.files):
            raise StopIteration
        path = self.files[self.count]

        if self.video_flag[self.count]:
            # Video frame
            for _ in range(self.vid_stride):
                self.cap.grab()
            ret_val, im0 = self.cap.retrieve()
            while not ret_val:
                self.count += 1
                if self.count == len(self.files):
                    raise StopIteration
                path = self.files[self.count]
                self._new_video(path)
                ret_val, im0 = self.cap.read()
            self.frame += 1
            s = f'video {self.count + 1}/{len(self.files)} ({self.frame}/{self.frames}) {path}: '
        else:
            # Image
            im0 = cv2.imread(path)
            assert im0 is not None, f'Image Not Found {path}'
            s = f'image {self.count + 1}/{len(self.files)} {path}: '
            self.count += 1

        if self.transforms:
            im = self.transforms(im0)
        else:
            im = LetterBox(self.imgsz, self.auto, stride=self.stride)(image=im0)
            im = im.transpose((2,0,1))[::-1]  # HWC to CHW, BGR to RGB
            im = np.ascontiguousarray(im)

        return path, im, im0, self.cap, s, None

    def __len__(self):
        return len(self.files)


class LoadPilAndNumpy:
    """Loader for PIL Images or numpy arrays"""
    def __init__(self, im0, imgsz=640, stride=32, auto=True, transforms=None):
        if not isinstance(im0, list):
            im0 = [im0]
        self.im0 = [self._single_check(im) for im in im0]
        self.imgsz = imgsz
        self.stride = stride
        self.auto = auto
        self.transforms = transforms
        self.paths = [f"image{i}.jpg" for i in range(len(self.im0))]

    @staticmethod
    def _single_check(im):
        assert isinstance(im, (Image.Image, np.ndarray)), f"Expected PIL/np.ndarray but got {type(im)}"
        if isinstance(im, Image.Image):
            im = np.asarray(im)[:, :, ::-1]  # RGB -> BGR
            im = np.ascontiguousarray(im)
        return im

    def _single_preprocess(self, im):
        if self.transforms:
            return self.transforms(im)
        im = LetterBox(self.imgsz, self.auto, stride=self.stride)(image=im)
        im = im.transpose((2,0,1))[::-1]
        return np.ascontiguousarray(im)

    def __iter__(self):
        self.count = 0
        return self

    def __next__(self):
        if self.count == 1:
            raise StopIteration
        im = [self._single_preprocess(im) for im in self.im0]
        im = np.stack(im, 0) if len(im) > 1 else im[0][None]
        self.count += 1
        return self.paths, im, self.im0, None, ''


if __name__ == "__main__":
    # Test LoadPilAndNumpy
    img = cv2.imread("assets/bus.jpg")
    dataset = LoadPilAndNumpy(im0=img)
    for d in dataset:
        print(d[0])