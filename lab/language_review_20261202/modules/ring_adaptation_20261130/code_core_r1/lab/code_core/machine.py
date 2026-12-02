"""Baseline manifest of the machine a run happened on: OS, Python, cores, RAM, peak memory of this process.
Standard library only; every value that cannot be read is recorded as None rather than guessed."""
import os, platform, sys


def total_ram_mb():
    try:
        if sys.platform == 'win32':
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong),
                            ('ullTotalPhys', ctypes.c_ulonglong), ('ullAvailPhys', ctypes.c_ulonglong),
                            ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                            ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong),
                            ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
            m = MEMORYSTATUSEX()
            m.dwLength = ctypes.sizeof(m)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return {'total_mb': m.ullTotalPhys // 2**20, 'available_mb': m.ullAvailPhys // 2**20}
            return None
        info = {}
        with open('/proc/meminfo') as fh:
            for line in fh:
                k, v = line.split(':', 1)
                info[k] = int(v.split()[0]) // 1024
        return {'total_mb': info.get('MemTotal'), 'available_mb': info.get('MemAvailable')}
    except Exception:
        return None


def peak_rss_mb():
    try:
        if sys.platform == 'win32':
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD),
                            ('PeakWorkingSetSize', ctypes.c_size_t), ('WorkingSetSize', ctypes.c_size_t),
                            ('QuotaPeakPagedPoolUsage', ctypes.c_size_t), ('QuotaPagedPoolUsage', ctypes.c_size_t),
                            ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t), ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
                            ('PagefileUsage', ctypes.c_size_t), ('PeakPagefileUsage', ctypes.c_size_t)]
            c = PMC()
            c.cb = ctypes.sizeof(c)
            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            if ctypes.windll.psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
                return round(c.PeakWorkingSetSize / 2**20, 1)
            return None
        import resource
        kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(kb / 1024 / (1024 if sys.platform == 'darwin' else 1), 1)
    except Exception:
        return None


def manifest():
    return {'os': platform.platform(), 'machine': platform.machine(), 'python': sys.version.split()[0],
            'cpu_count': os.cpu_count(), 'ram': total_ram_mb(), 'peak_rss_mb_this_process': peak_rss_mb()}
