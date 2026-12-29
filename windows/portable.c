/* Included by launcher.c only for the single-file Windows build.
   Use the same private runtime and job as the portable folder. The payload
   is a fixed list of plain resources, never commands or user-supplied paths. */
#include <string.h>

typedef struct {
    const wchar_t *name;
    DWORD size;
    WORD resource;
} PayloadFile;
#include "payload.h"

static wchar_t local[LIMIT], staging[LIMIT], entry[LIMIT];
static BYTE block[131072];

static BOOL ensure_directory(const wchar_t *path) {
    if (!CreateDirectoryW(path, NULL) && GetLastError() != ERROR_ALREADY_EXISTS) return FALSE;
    return regular_entry(path, TRUE);
}

static BOOL join_path(const wchar_t *base, const wchar_t *name) {
    return SUCCEEDED(StringCchPrintfW(entry, LIMIT, L"%s\\%s", base, name));
}

/* Verify length and contents, including the engine, before reusing the
   cache. Never truncate or repair an unexpected existing file in place. */
static BOOL payload_file(const PayloadFile *item, BOOL create) {
    HRSRC resource;
    HANDLE file;
    LARGE_INTEGER size;
    const BYTE *data = NULL;
    DWORD offset = 0, done = 0;
    BOOL ok = FALSE;
    if (item->size) {
        resource = FindResourceW(NULL, MAKEINTRESOURCEW(item->resource), RT_RCDATA);
        if (!resource || SizeofResource(NULL, resource) != item->size) return FALSE;
        data = LockResource(LoadResource(NULL, resource));
        if (!data) return FALSE;
    }
    if (!create && !regular_entry(entry, FALSE)) return FALSE;
    file = CreateFileW(entry, create ? GENERIC_WRITE : GENERIC_READ, FILE_SHARE_READ, NULL,
                       create ? CREATE_NEW : OPEN_EXISTING,
                       FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_SEQUENTIAL_SCAN, NULL);
    if (file == INVALID_HANDLE_VALUE) return FALSE;
    if (create) {
        ok = !item->size || (WriteFile(file, data, item->size, &done, NULL) && done == item->size);
    } else if (GetFileSizeEx(file, &size) && size.QuadPart == item->size) {
        while (offset < item->size) {
            DWORD count = min(item->size - offset, (DWORD)sizeof(block));
            if (!ReadFile(file, block, count, &done, NULL) || done != count ||
                memcmp(block, data + offset, count)) break;
            offset += count;
        }
        ok = offset == item->size;
    }
    return CloseHandle(file) && ok;
}

static BOOL count_children(const wchar_t *parent, size_t *total) {
    WIN32_FIND_DATAW info;
    HANDLE search;
    BOOL ok;
    if (!join_path(parent, L"*")) return FALSE;
    search = FindFirstFileW(entry, &info);
    if (search == INVALID_HANDLE_VALUE) return FALSE;
    do {
        if (!wcscmp(info.cFileName, L".") || !wcscmp(info.cFileName, L"..")) continue;
        if (info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) {
            FindClose(search);
            return FALSE;
        }
        ++*total;
    } while (FindNextFileW(search, &info));
    ok = GetLastError() == ERROR_NO_MORE_FILES;
    FindClose(search);
    return ok;
}

static BOOL materialize(const wchar_t *root, BOOL create) {
    size_t index, count = 0;
    static wchar_t current[LIMIT];
    if (!regular_entry(root, TRUE) || (!create && !count_children(root, &count))) return FALSE;
    for (index = 0; index < ARRAYSIZE(directories); ++index) {
        if (FAILED(StringCchPrintfW(current, LIMIT, L"%s\\%s", root, directories[index]))) return FALSE;
        if (create) {
            if (!CreateDirectoryW(current, NULL)) return FALSE;
        } else if (!regular_entry(current, TRUE) || !count_children(current, &count)) {
            return FALSE;
        }
    }
    /* All listed entries must exist. An extra module is also a mismatch. */
    if (!create && count != ARRAYSIZE(directories) + ARRAYSIZE(payload)) return FALSE;
    for (index = 0; index < ARRAYSIZE(payload); ++index) {
        if (!join_path(root, payload[index].name) || !payload_file(&payload[index], create)) return FALSE;
    }
    return TRUE;
}

static BOOL prepare_payload(void) {
    DWORD length = GetEnvironmentVariableW(L"LOCALAPPDATA", local, LIMIT);
    wchar_t drive[] = L"C:\\";
    if (length < 3 || length >= LIMIT || local[1] != L':' || local[2] != L'\\') return FALSE;
    drive[0] = local[0];
    if (GetDriveTypeW(drive) != DRIVE_FIXED || !regular_entry(local, TRUE)) return FALSE;
    if (FAILED(StringCchCatW(local, LIMIT, L"\\OverlayLab")) || !ensure_directory(local) ||
        FAILED(StringCchCatW(local, LIMIT, L"\\Portable")) || !ensure_directory(local) ||
        FAILED(StringCchPrintfW(folder, LIMIT, L"%s\\%s", local, PAYLOAD_ID))) return FALSE;

    if (GetFileAttributesW(folder) == INVALID_FILE_ATTRIBUTES) {
        /* A concurrent or interrupted first launch cannot expose half a runtime. */
        if (GetLastError() != ERROR_FILE_NOT_FOUND ||
            FAILED(StringCchPrintfW(staging, LIMIT, L"%s\\stage-%lu-%llu", local,
                                    GetCurrentProcessId(), GetTickCount64())) ||
            !CreateDirectoryW(staging, NULL) || !materialize(staging, TRUE)) return FALSE;
        if (!MoveFileW(staging, folder) && GetLastError() != ERROR_ALREADY_EXISTS) return FALSE;
    }
    return materialize(folder, FALSE);
}
