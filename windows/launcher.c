/* An offline Windows GUI entry point. Never interpret an arbitrary command line. */
#define WIN32_LEAN_AND_MEAN
#define UNICODE
#define _UNICODE
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <strsafe.h>
#include <wchar.h>

#define LIMIT 32767
static wchar_t folder[LIMIT];
static wchar_t runtime[LIMIT];
static wchar_t python[LIMIT];
static wchar_t command[LIMIT];
static wchar_t system_dir[LIMIT];

static BOOL regular_entry(const wchar_t *name, BOOL directory) {
    DWORD attrs = GetFileAttributesW(name);
    if (attrs == INVALID_FILE_ATTRIBUTES || (attrs & FILE_ATTRIBUTE_REPARSE_POINT)) {
        return FALSE;
    }
    return !!(attrs & FILE_ATTRIBUTE_DIRECTORY) == !!directory;
}

#ifdef STANDALONE
#include "portable.c"
#endif

static int fail(BOOL diagnostic, int code) {
    if (!diagnostic) {
        MessageBoxW(NULL,
            L"Stockfish Overlay could not start. Check that the complete application "
            L"folder is present and reinstall from a verified copy if needed.\n\n"
            L"Stockfish Overlay başlatılamadı. Uygulama klasörünü kontrol edin. "
            L"Gerekirse doğrulanmış bir kopyadan yeniden kurun.",
            L"Stockfish Overlay", MB_OK | MB_ICONERROR);
    }
    return code;
}

/* Put the interpreter in our unnamed process job at creation time. Only
   this launcher owns the job handle. A crash cannot leave a child waiting
   on UCI pipes, even if the launcher dies before CreateProcessW returns. */
static BOOL launch_runtime(HANDLE job, PROCESS_INFORMATION *process) {
    STARTUPINFOEXW startup = {0};
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = {0};
    SIZE_T bytes = 0;
    BOOL started = FALSE;
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    if (!SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limits, sizeof(limits))) {
        return FALSE;
    }
    InitializeProcThreadAttributeList(NULL, 1, 0, &bytes);
    if (!bytes) return FALSE;
    startup.StartupInfo.cb = sizeof(startup);
    startup.lpAttributeList = HeapAlloc(GetProcessHeap(), 0, bytes);
    if (!startup.lpAttributeList) return FALSE;
    if (InitializeProcThreadAttributeList(startup.lpAttributeList, 1, 0, &bytes)) {
        if (UpdateProcThreadAttribute(startup.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_JOB_LIST,
                                      &job, sizeof(job), NULL, NULL)) {
            started = CreateProcessW(python, command, NULL, NULL, FALSE,
                                     CREATE_NO_WINDOW | EXTENDED_STARTUPINFO_PRESENT,
                                     NULL, runtime, &startup.StartupInfo, process);
        }
        DeleteProcThreadAttributeList(startup.lpAttributeList);
    }
    HeapFree(GetProcessHeap(), 0, startup.lpAttributeList);
    return started;
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR args, int show) {
    PROCESS_INFORMATION proc = {0};
    HANDLE job;
    DWORD length, status = ERROR_GEN_FAILURE;
#ifndef STANDALONE
    wchar_t *tail;
#endif
    BOOL diagnostic = !wcscmp(args, L"--self-test");
    (void)instance;
    (void)previous;
    (void)show;

#ifdef STANDALONE
    if (!*args) args = L"--tracking";
    else if (!wcscmp(args, L"--study")) args = L"";
#endif
    if (*args && !diagnostic && wcscmp(args, L"--manual") && wcscmp(args, L"--tracking")) {
        return ERROR_INVALID_PARAMETER;
    }
#ifdef STANDALONE
    if (!prepare_payload()) return fail(diagnostic, ERROR_INVALID_DATA);
#else
    length = GetModuleFileNameW(NULL, folder, LIMIT);
    if (length == 0 || length >= LIMIT || !(tail = wcsrchr(folder, L'\\'))) {
        return fail(diagnostic, ERROR_BAD_PATHNAME);
    }
    *tail = 0;
#endif
    if (FAILED(StringCchPrintfW(runtime, LIMIT, L"%s\\runtime", folder)) ||
        FAILED(StringCchPrintfW(python, LIMIT, L"%s\\pythonw.exe", runtime)) ||
        FAILED(StringCchPrintfW(command, LIMIT, L"\"%s\" -I -B -X utf8 -m desktop_start %s", python, args))) {
        return fail(diagnostic, ERROR_FILENAME_EXCED_RANGE);
    }
    length = GetSystemDirectoryW(system_dir, LIMIT);
    if (!length || length >= LIMIT || !regular_entry(runtime, TRUE) ||
        !regular_entry(python, FALSE) || !SetEnvironmentVariableW(L"PATH", system_dir)) {
        return fail(diagnostic, ERROR_BAD_ENVIRONMENT);
    }
    job = CreateJobObjectW(NULL, NULL);
    if (!job || !launch_runtime(job, &proc)) {
        if (job) CloseHandle(job);
        return fail(diagnostic, ERROR_PROCESS_ABORTED);
    }
    CloseHandle(proc.hThread);
    if (WaitForSingleObject(proc.hProcess, INFINITE) == WAIT_OBJECT_0) {
        GetExitCodeProcess(proc.hProcess, &status);
    }
    CloseHandle(proc.hProcess);
    CloseHandle(job);
    return status ? fail(diagnostic, (int)status) : 0;
}
