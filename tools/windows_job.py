"""Run a bounded Windows verification process and all its descendants in one private job.

Match the launcher's creation-time assignment. A post-launch PID lookup would
race a fast interpreter or virtual environment redirector. Only the two
duplicated standard streams are inheritable. The job dies with the driver.
"""

from __future__ import annotations

import ctypes as c
import math
import os
import subprocess
import time
from contextlib import ExitStack
from ctypes.wintypes import BOOL, DWORD, HANDLE, LPCWSTR, LPVOID, LPWSTR, WORD
from pathlib import Path

SIZE_T = c.c_size_t
JOB_LIST = 0x2000D
HANDLE_LIST = 0x20002
STARTF_USESTDHANDLES = 0x100
EXTENDED_STARTUPINFO_PRESENT = 0x80000
CREATE_UNICODE_ENVIRONMENT = 0x400
KILL_ON_JOB_CLOSE = 0x2000
JOB_BASIC_ACCOUNTING = 1
JOB_PROCESS_IDS = 3
JOB_EXTENDED_LIMITS = 9
WAIT_TIMEOUT = 258
SYNCHRONIZE = 0x100000
QUERY_LIMITED = 0x1000


class _Limits(c.Structure):
    _fields_ = [
        ('time_limits', c.c_int64 * 2),
        ('flags', DWORD),
        ('working_set', SIZE_T * 2),
        ('process_limit', DWORD),
        ('affinity', SIZE_T),
        ('priority', DWORD),
        ('scheduling', DWORD),
        ('io', c.c_uint64 * 6),
        ('memory', SIZE_T * 4),
    ]


class _Accounting(c.Structure):
    _fields_ = [
        ('times', c.c_int64 * 4),
        ('page_faults', DWORD),
        ('total', DWORD),
        ('active', DWORD),
        ('terminated', DWORD),
    ]


class _Members(c.Structure):
    # The normal verification tree has an interpreter, a possible redirector
    # and an engine. Overflow is an error, never a reason to scan the host.
    _fields_ = [('assigned', DWORD), ('count', DWORD), ('ids', SIZE_T * 64)]


class _Startup(c.Structure):
    _fields_ = [
        ('size', DWORD),
        ('reserved', LPWSTR),
        ('desktop', LPWSTR),
        ('title', LPWSTR),
        ('window', DWORD * 7),
        ('flags', DWORD),
        ('show', WORD),
        ('reserved_bytes', WORD),
        ('reserved_data', LPVOID),
        ('stdin', HANDLE),
        ('stdout', HANDLE),
        ('stderr', HANDLE),
        ('attributes', LPVOID),
    ]


class _Process(c.Structure):
    _fields_ = [('process', HANDLE), ('thread', HANDLE), ('pid', DWORD), ('tid', DWORD)]


def _kernel():
    dll = c.WinDLL('kernel32', use_last_error=True)

    def bind(name, result, *arguments):
        function = getattr(dll, name)
        function.restype = result
        function.argtypes = arguments

    bind('CreateJobObjectW', HANDLE, LPVOID, LPCWSTR)
    bind('SetInformationJobObject', BOOL, HANDLE, DWORD, LPVOID, DWORD)
    bind('QueryInformationJobObject', BOOL, HANDLE, DWORD, LPVOID, DWORD, LPVOID)
    bind('TerminateJobObject', BOOL, HANDLE, DWORD)
    bind('OpenProcess', HANDLE, DWORD, BOOL, DWORD)
    bind('IsProcessInJob', BOOL, HANDLE, HANDLE, c.POINTER(BOOL))
    bind('CloseHandle', BOOL, HANDLE)
    bind('GetCurrentProcess', HANDLE)
    bind('GetProcessId', DWORD, HANDLE)
    bind('DuplicateHandle', BOOL, HANDLE, HANDLE, HANDLE, c.POINTER(HANDLE), DWORD, BOOL, DWORD)
    bind('InitializeProcThreadAttributeList', BOOL, LPVOID, DWORD, DWORD, c.POINTER(SIZE_T))
    bind('UpdateProcThreadAttribute', BOOL, LPVOID, DWORD, SIZE_T, LPVOID, SIZE_T, LPVOID, LPVOID)
    bind('DeleteProcThreadAttributeList', None, LPVOID)
    bind(
        'CreateProcessW',
        BOOL,
        LPCWSTR,
        LPWSTR,
        LPVOID,
        LPVOID,
        BOOL,
        DWORD,
        LPVOID,
        LPCWSTR,
        c.POINTER(_Startup),
        c.POINTER(_Process),
    )
    bind('WaitForSingleObject', DWORD, HANDLE, DWORD)
    bind('GetExitCodeProcess', BOOL, HANDLE, c.POINTER(DWORD))
    return dll


def _check(value):
    if not value:
        raise c.WinError(c.get_last_error())
    return value


def _start(api, job, command, cwd, env, log, flags):
    import msvcrt

    with ExitStack() as handles:

        def duplicate(stream):
            current = api.GetCurrentProcess()
            source = msvcrt.get_osfhandle(stream.fileno())
            handle = HANDLE()
            _check(api.DuplicateHandle(current, source, current, c.byref(handle), 0, True, 2))
            handles.callback(api.CloseHandle, handle)
            return handle.value

        read = duplicate(handles.enter_context(open(os.devnull, 'rb')))
        write = duplicate(log)
        size = SIZE_T()
        api.InitializeProcThreadAttributeList(None, 2, 0, c.byref(size))
        if c.get_last_error() != 122 or not size.value:  # ERROR_INSUFFICIENT_BUFFER
            raise c.WinError(c.get_last_error())
        attributes = c.create_string_buffer(size.value)
        _check(api.InitializeProcThreadAttributeList(attributes, 2, 0, c.byref(size)))
        handles.callback(api.DeleteProcThreadAttributeList, attributes)
        jobs = (HANDLE * 1)(job)
        streams = (HANDLE * 2)(read, write)
        for attribute, values in ((HANDLE_LIST, streams), (JOB_LIST, jobs)):
            _check(
                api.UpdateProcThreadAttribute(attributes, 0, attribute, values, c.sizeof(values), None, None)
            )
        startup = _Startup(
            size=c.sizeof(_Startup),
            flags=STARTF_USESTDHANDLES,
            stdin=read,
            stdout=write,
            stderr=write,
            attributes=c.addressof(attributes),
        )
        process = _Process()
        args = c.create_unicode_buffer(subprocess.list2cmdline(command))
        block = c.create_unicode_buffer(''.join(f'{key}={env[key]}\0' for key in sorted(env, key=str.upper)))
        _check(
            api.CreateProcessW(
                os.fspath(command[0]),
                args,
                None,
                None,
                True,
                flags | CREATE_UNICODE_ENVIRONMENT | EXTENDED_STARTUPINFO_PRESENT,
                block,
                os.fspath(cwd),
                c.byref(startup),
                c.byref(process),
            )
        )
        api.CloseHandle(process.thread)
        return process.process


def _accounting(api, job):
    info = _Accounting()
    _check(api.QueryInformationJobObject(job, JOB_BASIC_ACCOUNTING, c.byref(info), c.sizeof(info), None))
    return info


def _drain(api, job, seconds):
    end = time.monotonic() + seconds
    while True:
        info = _accounting(api, job)
        if not info.active:
            return info
        if time.monotonic() >= end:
            return None
        time.sleep(0.01)


def _stop_tree(api, job, root_process):
    # Termination is asynchronous. The job's active count can reach zero
    # before Windows releases open files. Wait on the actual process handles.
    root_pid = _check(api.GetProcessId(root_process))
    total = _accounting(api, job).total
    members = _Members()
    _check(api.QueryInformationJobObject(job, JOB_PROCESS_IDS, c.byref(members), c.sizeof(members), None))
    if members.count != members.assigned:
        raise RuntimeError('Incomplete verification job membership.')
    with ExitStack() as handles:
        pending = [root_process]
        for pid in members.ids[: members.count]:
            if pid == root_pid:
                continue
            process = api.OpenProcess(SYNCHRONIZE | QUERY_LIMITED, False, pid)
            if not process and c.get_last_error() == 87:  # already exited
                continue
            handles.callback(api.CloseHandle, _check(process))
            owned = BOOL()
            _check(api.IsProcessInJob(process, job, c.byref(owned)))
            if owned.value:
                pending.append(process)
        # Only the private job is a termination target. Never terminate a PID.
        _check(api.TerminateJobObject(job, WAIT_TIMEOUT))
        deadline = time.monotonic() + 5
        for process in pending:
            remaining = max(0, math.ceil((deadline - time.monotonic()) * 1000))
            result = api.WaitForSingleObject(process, remaining)
            if result == WAIT_TIMEOUT:
                raise RuntimeError('Timed out waiting for the verification process to close.')
            if result:
                raise c.WinError(c.get_last_error())
        after = _drain(api, job, max(0, deadline - time.monotonic()))
        if after is None:
            raise RuntimeError('Verification process tree did not drain after termination.')
        if total != after.total:
            raise RuntimeError('Job membership changed during termination. Cleanup is unverified.')


def run(command, *, cwd, env, stdin, stdout, stderr, creationflags, timeout):
    """Run one fixed executable. No shell, unbounded wait, breakaway or inherited environment."""
    if os.name != 'nt' or c.sizeof(HANDLE) != 8:
        raise ValueError('Windows x64 required.')
    budgets = {
        subprocess.DETACHED_PROCESS: 3600,
        subprocess.CREATE_NO_WINDOW: 3600,
        subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS: 10800,
    }
    # Leave the ordinary build and diagnostic deadlines unchanged. One
    # offscreen endurance process can exercise 24 hours plus startup and
    # shutdown. Keep even this long-running job detached and low priority.
    if env and env.get('QT_QPA_PLATFORM') == 'offscreen':
        budgets[subprocess.DETACHED_PROCESS | subprocess.BELOW_NORMAL_PRIORITY_CLASS] = 86400 + 300
    if (
        not command
        or stdin != subprocess.DEVNULL
        or stderr != subprocess.STDOUT
        or not 0 < timeout <= budgets.get(creationflags, 0)
        or not Path(command[0]).is_absolute()
        or not Path(cwd).is_absolute()
        or not env
        or any('\0' in os.fspath(arg) for arg in command)
        or '\0' in os.fspath(cwd)
        or any(not k or '=' in k or '\0' in k or '\0' in v for k, v in env.items())
        or len({key.upper() for key in env}) != len(env)
    ):
        raise ValueError('Invalid Windows verification process configuration.')
    api = _kernel()
    with ExitStack() as handles:
        job = _check(api.CreateJobObjectW(None, None))
        handles.callback(api.CloseHandle, job)
        limits = _Limits(flags=KILL_ON_JOB_CLOSE)
        _check(api.SetInformationJobObject(job, JOB_EXTENDED_LIMITS, c.byref(limits), c.sizeof(limits)))
        process = _start(api, job, command, cwd, env, stdout, creationflags)
        handles.callback(api.CloseHandle, process)
        result = api.WaitForSingleObject(process, math.ceil(timeout * 1000))
        if result == WAIT_TIMEOUT:
            _stop_tree(api, job, process)
            raise subprocess.TimeoutExpired(command, timeout)
        if result:
            raise c.WinError(c.get_last_error())
        status = DWORD()
        _check(api.GetExitCodeProcess(process, c.byref(status)))
        if _drain(api, job, 0.5) is None:
            _stop_tree(api, job, process)
            raise RuntimeError(f'Verification process exited with {status.value} and left a child running.')
        return subprocess.CompletedProcess(command, status.value)
