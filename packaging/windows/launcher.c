// Windows GUI entry point. Use the private runtime next to this executable.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>

typedef int (__cdecl *PythonMain)(int, wchar_t **);

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command, int show) {
    HMODULE python = LoadLibraryExW(L"python314.dll", NULL,
        LOAD_LIBRARY_SEARCH_APPLICATION_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
    PythonMain run = python ? (PythonMain)GetProcAddress(python, "Py_Main") : NULL;
    if (!run) {
        MessageBoxW(NULL, L"Could not load the rt-PDF runtime. Please reinstall rt-PDF.",
                    L"rt-PDF", MB_OK | MB_ICONERROR);
        return 1;
    }

    int count;
    wchar_t **args = CommandLineToArgvW(GetCommandLineW(), &count);
    if (!args) return 1;
    // Pass the file path verbatim. Only the bundled module can be executed.
    wchar_t *argv[] = {args[0], L"-B", L"-m", L"rt_pdf", count > 1 ? args[1] : NULL, NULL};
    int status = run(count > 1 ? 5 : 4, argv);
    LocalFree(args);
    if (status != 0)
        MessageBoxW(NULL, L"rt-PDF closed unexpectedly. Please restart the application.",
                    L"rt-PDF", MB_OK | MB_ICONERROR);
    return status;
}
