"""Read native map artwork with the Windows GDI+ decoder."""
from contextlib import contextmanager
import ctypes as C
from ctypes import wintypes
import numpy as np

class Startup(C.Structure):
    _fields_ = [('version', C.c_uint), ('debug_callback', C.c_void_p),
                ('no_background_thread', wintypes.BOOL), ('no_codecs', wintypes.BOOL)]

class Rect(C.Structure):
    _fields_ = [(field, C.c_int) for field in ('x', 'y', 'width', 'height')]

class BitmapData(C.Structure):
    _fields_ = [('width', C.c_uint), ('height', C.c_uint), ('stride', C.c_int),
                ('format', C.c_int), ('pixels', C.c_void_p), ('reserved', C.c_size_t)]

def check(status):
    if status:
        raise OSError(f'Windows map image decoder returned status {status}')

@contextmanager
def open_rgb(path):
    gdi = C.WinDLL('gdiplus.dll', winmode=0x800)
    token = C.c_size_t()
    check(gdi.GdiplusStartup(C.byref(token), C.byref(Startup(1, None, 0, 1)), None))
    image = C.c_void_p()
    try:
        check(gdi.GdipCreateBitmapFromFile(C.c_wchar_p(str(path.resolve())), C.byref(image)))
        width, height = C.c_uint(), C.c_uint()
        check(gdi.GdipGetImageWidth(image, C.byref(width)))
        check(gdi.GdipGetImageHeight(image, C.byref(height)))
        rectangle = Rect(0, 0, width.value, height.value)
        data = BitmapData()
        check(gdi.GdipBitmapLockBits(image, C.byref(rectangle), 1, 0x21808, C.byref(data)))
        try:
            height, width = height.value, width.value
            first = data.pixels + min(0, (height - 1) * data.stride)
            buf = (C.c_uint8 * (abs(data.stride) * height)).from_address(first)
            array = np.ndarray((height, width, 3), np.uint8, buf,
                               offset=data.pixels - first, strides=(data.stride, 3, 1))
            yield array[:, :, ::-1]
        finally:
            check(gdi.GdipBitmapUnlockBits(image, C.byref(data)))
    finally:
        if image:
            gdi.GdipDisposeImage(image)
        gdi.GdiplusShutdown(token)
