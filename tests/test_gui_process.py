#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Launch the real GUI on a private X server, then request a graceful window close."""
import ctypes as C
from ctypes.util import find_library
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import time


class ClientMessage(C.Structure):
    _fields_ = [('type', C.c_int), ('serial', C.c_ulong), ('send_event', C.c_int),
                ('display', C.c_void_p), ('window', C.c_ulong), ('message_type', C.c_ulong),
                ('format', C.c_int), ('data', C.c_long * 5)]


class KeyEvent(C.Structure):
    _fields_ = [('type', C.c_int), ('serial', C.c_ulong), ('send_event', C.c_int),
                ('display', C.c_void_p), ('window', C.c_ulong), ('root', C.c_ulong),
                ('subwindow', C.c_ulong), ('time', C.c_ulong), ('x', C.c_int), ('y', C.c_int),
                ('x_root', C.c_int), ('y_root', C.c_int), ('state', C.c_uint),
                ('keycode', C.c_uint), ('same_screen', C.c_int)]


class Event(C.Union):
    _fields_ = [('client', ClientMessage), ('key', KeyEvent), ('padding', C.c_long * 24)]


class WindowAttributes(C.Structure):
    # XGetWindowAttributes writes the full Xlib structure even though we only read map_state.
    _fields_ = [('x', C.c_int), ('y', C.c_int), ('width', C.c_int), ('height', C.c_int),
                ('border_width', C.c_int), ('depth', C.c_int), ('visual', C.c_void_p),
                ('root', C.c_ulong), ('window_class', C.c_int), ('bit_gravity', C.c_int),
                ('win_gravity', C.c_int), ('backing_store', C.c_int),
                ('backing_planes', C.c_ulong), ('backing_pixel', C.c_ulong),
                ('save_under', C.c_int), ('colormap', C.c_ulong), ('map_installed', C.c_int),
                ('map_state', C.c_int), ('all_event_masks', C.c_long),
                ('your_event_mask', C.c_long), ('do_not_propagate_mask', C.c_long),
                ('override_redirect', C.c_int), ('screen', C.c_void_p)]


IS_VIEWABLE = 2  # X11 IsViewable
KEY_PRESS = 2
CLIENT_MESSAGE = 33
KEYSYM_F1 = 0xffbe


def find_window(x, display, child, title):
    deadline = time.monotonic() + 5
    observed_titles = set()
    while time.monotonic() < deadline and child.poll() is None:
        root, parent, children, count = C.c_ulong(), C.c_ulong(), C.POINTER(C.c_ulong)(), C.c_uint()
        if not x.XQueryTree(display, x.XDefaultRootWindow(display), C.byref(root), C.byref(parent), C.byref(children), C.byref(count)):
            raise RuntimeError('cannot inspect private X tree')
        try:
            for candidate in children[:count.value]:
                attributes = WindowAttributes()
                if not x.XGetWindowAttributes(display, candidate, C.byref(attributes)) or attributes.map_state != IS_VIEWABLE:
                    continue
                name = C.c_void_p()
                if x.XFetchName(display, candidate, C.byref(name)) and name.value:
                    try:
                        current_title = C.string_at(name)
                        observed_titles.add(current_title)
                        if current_title == title:
                            protocols, number = C.POINTER(C.c_ulong)(), C.c_int()
                            try:
                                if x.XGetWMProtocols(display, candidate, C.byref(protocols), C.byref(number)):
                                    if x.XInternAtom(display, b'WM_DELETE_WINDOW', 0) in protocols[:number.value]:
                                        return candidate
                            finally:
                                if protocols:
                                    x.XFree(protocols)
                    finally:
                        x.XFree(name)
        finally:
            if children:
                x.XFree(children)
        time.sleep(0.01)
    raise RuntimeError(f'real Qt window {title.decode()} did not appear (observed {sorted(observed_titles)})')


def check_process(x, display, binary, environment, arguments, config, help_title=None):
    with subprocess.Popen([str(binary), *arguments], env=environment,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
        try:
            window = find_window(x, display, child, b'QTScrobbler')
            if help_title:
                event = Event()
                root = x.XDefaultRootWindow(display)
                key = x.XKeysymToKeycode(display, KEYSYM_F1)
                # Xvfb has no window manager to assign focus to the mapped window.
                x.XSetInputFocus(display, window, 0, 0)
                event.key = KeyEvent(KEY_PRESS, 0, 1, display, window, root, 0, 0, 0, 0, 0, 0, 0, key, 1)
                if not key or not x.XSendEvent(display, window, 0, 0, C.byref(event)):
                    raise RuntimeError('private help shortcut failed')
                x.XSync(display, 0)
                find_window(x, display, child, help_title)

            event = Event()
            event.client = ClientMessage(CLIENT_MESSAGE, 0, 1, display, window,
                                         x.XInternAtom(display, b'WM_PROTOCOLS', 0), 32,
                                         (C.c_long * 5)(x.XInternAtom(display, b'WM_DELETE_WINDOW', 0), 0, 0, 0, 0))
            # Qt destroys the window before the process necessarily exits.
            if not x.XSendEvent(display, window, 0, 0, C.byref(event)):
                raise RuntimeError('window close request failed')
            x.XSync(display, 0)
            _, errors = child.communicate(timeout=5)
            if child.returncode or errors:
                raise RuntimeError(f'GUI close failed ({child.returncode}): {errors.decode(errors="replace")}')
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate(timeout=5)

    if not config.is_file() or '[window]' not in config.read_text(encoding='utf-8'):
        raise RuntimeError(f'GUI did not persist its window settings in {config.name}')


def main():
    binary = Path(sys.argv[1]).resolve()
    if not binary.is_file() or not shutil.which('Xvfb') or not find_library('X11'):
        raise RuntimeError('GUI binary, Xvfb and libX11 are mandatory for display-backed workflow')
    x = C.CDLL(find_library('X11'))
    x.XOpenDisplay.argtypes, x.XOpenDisplay.restype = [C.c_char_p], C.c_void_p
    x.XDefaultRootWindow.argtypes, x.XDefaultRootWindow.restype = [C.c_void_p], C.c_ulong
    x.XQueryTree.argtypes = [C.c_void_p, C.c_ulong, C.POINTER(C.c_ulong), C.POINTER(C.c_ulong), C.POINTER(C.POINTER(C.c_ulong)), C.POINTER(C.c_uint)]
    x.XGetWindowAttributes.argtypes = [C.c_void_p, C.c_ulong, C.POINTER(WindowAttributes)]
    x.XGetWMProtocols.argtypes = [C.c_void_p, C.c_ulong, C.POINTER(C.POINTER(C.c_ulong)), C.POINTER(C.c_int)]
    x.XFetchName.argtypes = [C.c_void_p, C.c_ulong, C.POINTER(C.c_void_p)]
    x.XInternAtom.argtypes, x.XInternAtom.restype = [C.c_void_p, C.c_char_p, C.c_int], C.c_ulong
    x.XKeysymToKeycode.argtypes, x.XKeysymToKeycode.restype = [C.c_void_p, C.c_ulong], C.c_ubyte
    x.XSetInputFocus.argtypes = [C.c_void_p, C.c_ulong, C.c_int, C.c_ulong]
    x.XSendEvent.argtypes = [C.c_void_p, C.c_ulong, C.c_int, C.c_long, C.POINTER(Event)]
    x.XSync.argtypes = [C.c_void_p, C.c_int]
    x.XFree.argtypes = [C.c_void_p]
    x.XCloseDisplay.argtypes = [C.c_void_p]
    with tempfile.TemporaryDirectory(prefix='qtscrobbler-display-') as temporary:
        home = Path(temporary)
        read_fd, write_fd = os.pipe()
        server_log = (home / 'xvfb.log').open('w+')
        # -noreset: a server reset rewrites the display number to -displayfd, which is fatal
        # ("Cannot write display number") once nobody reads it; the pipe also stays open.
        server = subprocess.Popen(['Xvfb', '-displayfd', str(write_fd), '-noreset', '-screen', '0', '1024x768x24',
                                   '-nolisten', 'tcp'],
                                  pass_fds=(write_fd,), stdout=server_log, stderr=server_log)
        os.close(write_fd)
        display = None
        try:
            # Shared CI runners can need several seconds before Xvfb reports its display.
            if not select.select([read_fd], [], [], 20)[0]:
                server_log.seek(0)
                raise RuntimeError('private X server did not start: ' + server_log.read())
            display_name = b':' + os.read(read_fd, 32).strip()
            # Xvfb can announce its display shortly before it accepts clients on slow
            # (sanitizer) runs; retry briefly and keep its log for a real failure.
            connect_deadline = time.monotonic() + 10
            while not (display := x.XOpenDisplay(display_name)) and time.monotonic() < connect_deadline:
                if server.poll() is not None:
                    break
                time.sleep(0.1)
            if not display:
                server_log.seek(0)
                raise RuntimeError(f'cannot connect to private X server {display_name.decode()} '
                                   f'(Xvfb exit status {server.poll()}): ' + server_log.read())
            config = home / 'custom.ini'
            config.touch()
            environment = os.environ.copy()
            environment.update(HOME=temporary, XDG_CONFIG_HOME=temporary, XDG_CACHE_HOME=temporary,
                               XDG_RUNTIME_DIR=temporary, DISPLAY=display_name.decode(),
                               XDG_CONFIG_DIRS=str(home / 'system'), QT_QPA_PLATFORM='xcb',
                               QT_XCB_GL_INTEGRATION='none', LC_ALL='C.UTF-8', LANGUAGE='')
            check_process(x, display, binary, environment, ['--config', str(config), '--verbose=0'], config)
            environment.update(LC_ALL='de_DE.UTF-8', LANGUAGE='de')
            check_process(x, display, binary, environment, [], home / 'qtscrob' / 'qtscrob.conf',
                          b'QTScrobbler-Hilfe')
            print('PASS: private X11 GUI used custom and default settings and opened the translated Help dialog')
        finally:
            if display:
                x.XCloseDisplay(display)
            if read_fd >= 0:
                os.close(read_fd)
            server.terminate()
            server.wait(timeout=5)
            server_log.close()


if __name__ == '__main__':
    main()
