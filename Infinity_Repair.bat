@echo off
title Infinity Repair
echo.
echo  Infinity Repair - returning Windows desktop to normal...
echo.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s = Get-Content -Raw -LiteralPath '%~f0'; $i = $s.IndexOf('#PS' + 'START'); Invoke-Expression $s.Substring($i)"
echo.
echo  Done. You can close this window.
pause >nul
exit /b

#PSSTART
$ErrorActionPreference = 'SilentlyContinue'

# 1) Stop Infinity (only Infinity, not other Python apps)
Write-Host ' [1/6] Closing Infinity...'
Get-CimInstance Win32_Process | Where-Object {
    $_.Name -eq 'Infinity Windows Visual.exe' -or
    (($_.Name -eq 'pythonw.exe' -or $_.Name -eq 'python.exe') -and $_.CommandLine -and
     $_.CommandLine -match 'InfinityWindowsVisual|WinVisual|\\main\.py')
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Sleep -Milliseconds 800

Add-Type -TypeDefinition @'
using System;
using System.Text;
using System.Runtime.InteropServices;
public static class InfFix {
    public delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc p, IntPtr l);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll", EntryPoint = "GetWindowLongPtrW")] public static extern IntPtr GetWindowLongPtr(IntPtr h, int i);
    [DllImport("user32.dll")] public static extern bool GetLayeredWindowAttributes(IntPtr h, out uint key, out byte alpha, out uint flags);
    [DllImport("user32.dll")] public static extern bool SetLayeredWindowAttributes(IntPtr h, uint key, byte alpha, uint flags);
    [DllImport("user32.dll")] public static extern bool RedrawWindow(IntPtr h, IntPtr r, IntPtr g, uint f);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr FindWindow(string c, string n);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr FindWindowEx(IntPtr p, IntPtr a, string c, string n);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
    [StructLayout(LayoutKind.Sequential)] public struct ANIM { public uint cb; public int minAnimate; }
    [DllImport("user32.dll", EntryPoint = "SystemParametersInfoW")] public static extern bool SpiAnim(uint a, uint b, ref ANIM c, uint d);
    [DllImport("user32.dll", EntryPoint = "SystemParametersInfoW", CharSet = CharSet.Unicode)] public static extern bool SpiStr(uint a, uint b, StringBuilder c, uint d);
    [StructLayout(LayoutKind.Sequential)] public struct RECT { public int l, t, r, b; }
    [StructLayout(LayoutKind.Sequential)] public struct APPBARDATA { public uint cbSize; public IntPtr hWnd; public uint msg; public uint edge; public RECT rc; public IntPtr lParam; }
    [DllImport("shell32.dll")] public static extern UIntPtr SHAppBarMessage(uint m, ref APPBARDATA d);

    public static int RestoreWindows() {
        int n = 0;
        EnumWindows(delegate (IntPtr h, IntPtr l) {
            if (IsWindowVisible(h)) {
                long ex = GetWindowLongPtr(h, -20).ToInt64();
                if ((ex & 0x80000) != 0) {
                    uint k, f; byte a;
                    if (GetLayeredWindowAttributes(h, out k, out a, out f) && (f & 2) != 0 && a < 20) {
                        SetLayeredWindowAttributes(h, 0, 255, 2);
                        RedrawWindow(h, IntPtr.Zero, IntPtr.Zero, 0x0001 | 0x0400 | 0x0080 | 0x0100);
                        n++;
                    }
                }
            }
            return true;
        }, IntPtr.Zero);
        return n;
    }

    public static void ShowTaskbars() {
        IntPtr main = FindWindow("Shell_TrayWnd", null);
        if (main != IntPtr.Zero) ShowWindow(main, 5);
        IntPtr prev = IntPtr.Zero;
        while ((prev = FindWindowEx(IntPtr.Zero, prev, "Shell_SecondaryTrayWnd", null)) != IntPtr.Zero) ShowWindow(prev, 5);
        APPBARDATA d = new APPBARDATA();
        d.cbSize = (uint)Marshal.SizeOf(typeof(APPBARDATA));
        d.hWnd = main;
        d.lParam = (IntPtr)2;          // always on top, no auto-hide
        SHAppBarMessage(10, ref d);
    }

    public static void EnableAnimations() {
        ANIM a = new ANIM();
        a.cb = (uint)Marshal.SizeOf(typeof(ANIM));
        a.minAnimate = 1;
        SpiAnim(0x0049, a.cb, ref a, 3);
    }

    public static void RefreshWallpaper() {
        StringBuilder sb = new StringBuilder(1024);
        SpiStr(0x0073, 1024, sb, 0);
        if (sb.Length > 0 && System.IO.File.Exists(sb.ToString())) SpiStr(0x0014, 0, sb, 3);
    }
}
'@

# 2) (removed: making invisible windows visible also uncovered system overlays -> black screen)
Write-Host ' [2/6] Skipping window changes (safe)...'

# 3) Windows animations back on
Write-Host ' [3/6] Turning Windows animations back on...'
[InfFix]::EnableAnimations()

# 4) Infinity no longer starts with Windows (can be turned on again later)
Write-Host ' [4/6] Removing Infinity from startup...'
Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'Infinity Windows Visual'
Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'WinVisual'

# 5) Restart Explorer (desktop, wallpaper, taskbar)
Write-Host ' [5/6] Restarting Explorer (desktop and taskbar)...'
Stop-Process -Name explorer -Force
Start-Sleep -Seconds 2
if (-not (Get-Process -Name explorer)) { Start-Process explorer.exe }
Start-Sleep -Seconds 3

# 6) Taskbar visible, wallpaper redrawn
Write-Host ' [6/6] Showing taskbar and redrawing wallpaper...'
[InfFix]::ShowTaskbars()
[InfFix]::RefreshWallpaper()
Write-Host ''
Write-Host ' If the screen is still black or some window is invisible: sign out and back in (Ctrl+Alt+Del - Sign out).'
