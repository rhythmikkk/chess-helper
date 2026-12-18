"""Small Win32 helpers for local capture, single-instance activation and RGBA overlays."""
import ctypes as c
from ctypes import wintypes as w
from PIL import Image

user = c.WinDLL('user32', use_last_error=True)
gdi = c.WinDLL('gdi32', use_last_error=True)
kernel = c.WinDLL('kernel32', use_last_error=True)


def api(dll, name, result, *args):
    method = getattr(dll, name)
    method.argtypes, method.restype = args,result
    return method


api(kernel,'CreateEventW',w.HANDLE,c.c_void_p,w.BOOL,w.BOOL,w.LPCWSTR)
api(kernel,'SetEvent',w.BOOL,w.HANDLE)
api(kernel,'CloseHandle',w.BOOL,w.HANDLE)
api(kernel,'WaitForSingleObject',w.DWORD,w.HANDLE,w.DWORD)
api(user,'GetAncestor',w.HWND,w.HWND,w.UINT)
api(user,'GetForegroundWindow',w.HWND)
api(user,'SetWindowPos',w.BOOL,w.HWND,w.HWND,c.c_int,c.c_int,c.c_int,c.c_int,w.UINT)
api(user,'GetWindowLongW',w.LONG,w.HWND,c.c_int)
api(user,'GetParent',w.HWND,w.HWND)
api(user,'GetDpiForWindow',w.UINT,w.HWND)
api(user,'CreateWindowExW',w.HWND,w.DWORD,w.LPCWSTR,w.LPCWSTR,w.DWORD,c.c_int,c.c_int,
    c.c_int,c.c_int,w.HWND,w.HMENU,w.HINSTANCE,c.c_void_p)
api(user,'ShowWindow',w.BOOL,w.HWND,c.c_int)
api(user,'DestroyWindow',w.BOOL,w.HWND)
api(user,'GetDC',w.HDC,w.HWND)
api(user,'ReleaseDC',c.c_int,w.HWND,w.HDC)
api(gdi,'CreateCompatibleDC',w.HDC,w.HDC)
api(gdi,'CreateDIBSection',w.HBITMAP,w.HDC,c.c_void_p,w.UINT,c.POINTER(c.c_void_p),w.HANDLE,w.DWORD)
api(gdi,'SelectObject',w.HANDLE,w.HDC,w.HANDLE)
api(gdi,'DeleteObject',w.BOOL,w.HANDLE)
api(gdi,'DeleteDC',w.BOOL,w.HDC)
api(gdi,'BitBlt',w.BOOL,w.HDC,c.c_int,c.c_int,c.c_int,c.c_int,w.HDC,c.c_int,c.c_int,w.DWORD)
api(gdi,'GdiFlush',w.BOOL)


api(user,'SetWindowLongW',w.LONG,w.HWND,c.c_int,w.LONG)
api(user,'IsIconic',w.BOOL,w.HWND)


def panel_frame(panel):
    """Keep Tk's undecorated popup in Alt+Tab and the taskbar."""
    hwnd=user.GetAncestor(panel.winfo_id(),2)
    style=user.GetWindowLongW(hwnd,-16)
    extended=user.GetWindowLongW(hwnd,-20)
    # WS_MINIMIZEBOX, WS_EX_APPWINDOW, no WS_EX_TOOLWINDOW.
    if not style & 0x20000 or extended & 0x80 or not extended & 0x40000:
        user.SetWindowLongW(hwnd,-16,style | 0x20000)
        user.SetWindowLongW(hwnd,-20,(extended | 0x40000) & ~0x80)
        user.SetWindowPos(hwnd,0,0,0,0,0,0x0037)
    return hwnd


class Instance:
    """A second launch signals the original window and exits before starting Tk."""
    def __init__(self,name=r'Local\ChessHelper.ScreenOverlay.v1'):
        c.set_last_error(0)
        self.event=kernel.CreateEventW(None,False,False,name)
        status=c.get_last_error()
        if not self.event:
            raise c.WinError(status)
        if status==183:  # ERROR_ALREADY_EXISTS
            kernel.SetEvent(self.event)
            self.close()

    def requested(self):
        return bool(self.event) and kernel.WaitForSingleObject(self.event,0)==0

    def close(self):
        if self.event:
            kernel.CloseHandle(self.event)
            self.event=None


def pin_handle(hwnd,force=False):
    if hwnd and (force or not user.GetWindowLongW(hwnd,-20) & 8):
        # HWND_TOPMOST; preserve size, position, focus and owner order.
        user.SetWindowPos(hwnd,-1,0,0,0,0,0x0013 | 0x0200)


class Surface:
    """Reusable top-down 32-bit DIB. Only the board rectangle is copied."""
    def __init__(self,size,height=None):
        self.height=height or size
        self.size=size
        self.dc=gdi.CreateCompatibleDC(None)
        if not self.dc:
            raise c.WinError()
        header=(c.c_int32*10)(40,size,-self.height,1 | (32<<16))
        addr=c.c_void_p()
        self.bitmap=gdi.CreateDIBSection(self.dc,header,0,c.byref(addr),None,0)
        if not self.bitmap:
            gdi.DeleteDC(self.dc)
            raise c.WinError()
        self.old=gdi.SelectObject(self.dc,self.bitmap)
        self.address=addr.value
        self.buffer=(c.c_ubyte*(4*size*self.height)).from_address(self.address)

    def close(self):
        if self.dc:
            gdi.SelectObject(self.dc,self.old)
            gdi.DeleteObject(self.bitmap)
            gdi.DeleteDC(self.dc)
            self.dc=None

    def read(self,x,y):
        screen=user.GetDC(None)
        if not screen:
            raise c.WinError()
        try:
            if not gdi.BitBlt(self.dc,0,0,self.size,self.size,screen,x,y,0x00CC0020):
                raise c.WinError()
            gdi.GdiFlush()
        finally:
            user.ReleaseDC(None,screen)
        return Image.frombytes('RGB',(self.size,self.size),self.buffer,'raw','BGRX')


api(gdi,'GetDeviceCaps',c.c_int,w.HDC,c.c_int)


def transition_rate(hwnd):
    """Prefer a whole number of refresh intervals on the current display."""
    dc=user.GetDC(hwnd)
    if not dc:
        return 60
    try:
        hz=gdi.GetDeviceCaps(dc,116)  # VREFRESH
    finally:
        user.ReleaseDC(hwnd,dc)
    if not 30<=hz<=540:
        return 60
    return hz / max(1,round(hz/72),(hz+89)//90)


def prepare_rgb(image):
    return image.width,image.height,image.tobytes('raw','BGRX')


def blit_rgb(hwnd,prepared):
    """Submit one top-down DIB to this window only, without queuing a Tk repaint."""
    width,height,pixels=prepared
    header=(c.c_int32*10)(40,width,-height,1 | (32<<16))
    dc=user.GetDC(hwnd)
    if not dc:
        return False
    try:
        lines=gdi.SetDIBitsToDevice(dc,0,0,width,height,0,0,0,height,pixels,c.byref(header),0)
        return bool(lines and gdi.GdiFlush())
    finally:
        user.ReleaseDC(hwnd,dc)


api(gdi,'SetDIBitsToDevice',c.c_int,w.HDC,c.c_int,c.c_int,w.DWORD,w.DWORD,
    c.c_int,c.c_int,w.UINT,w.UINT,c.c_char_p,c.c_void_p,w.UINT)


class Blend(c.Structure):
    _fields_=[('op',c.c_ubyte),('flags',c.c_ubyte),('alpha',c.c_ubyte),('format',c.c_ubyte)]


api(user,'UpdateLayeredWindow',w.BOOL,w.HWND,w.HDC,c.POINTER(w.POINT),c.POINTER(w.SIZE),
    w.HDC,c.POINTER(w.POINT),w.DWORD,c.POINTER(Blend),w.DWORD)


class Layer:
    """One click-through popup, with an independent alpha channel for each pixel."""
    def __init__(self,owner=None):
        # WS_EX_NOACTIVATE | LAYERED | TOOLWINDOW | TRANSPARENT | TOPMOST.
        self.hwnd=user.CreateWindowExW(0x080800A8,'STATIC',None,0x80000000,
                                      0,0,0,0,owner,None,None,None)
        if not self.hwnd:
            raise c.WinError()
        self.surface=None
        self.visible=False

    def update(self,area,rgba):
        x,y,_=area
        width,height=rgba.size
        if not self.surface or (self.surface.size,self.surface.height)!=rgba.size:
            if self.surface:
                self.surface.close()
            self.surface=Surface(width,height)
        pixels=rgba.tobytes('raw','BGRa')  # premultiplied RGBa
        c.memmove(self.surface.address,pixels,len(pixels))
        if not user.UpdateLayeredWindow(self.hwnd,None,w.POINT(x,y),w.SIZE(width,height),
                                         self.surface.dc,w.POINT(0,0),0,Blend(0,0,255,1),2):
            raise c.WinError()

    def present(self):
        if not self.visible:
            user.ShowWindow(self.hwnd,4)  # SW_SHOWNOACTIVATE
            self.visible=True

    def withdraw(self):
        if self.visible:
            user.ShowWindow(self.hwnd,0)
            self.visible=False

    def close(self):
        self.withdraw()
        if self.hwnd:
            user.DestroyWindow(self.hwnd)
            self.hwnd=None
        if self.surface:
            self.surface.close()
            self.surface=None
