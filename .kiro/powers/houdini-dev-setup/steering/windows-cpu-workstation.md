# Houdini UI on a Windows machine without a GPU

How to run the full Houdini UI (`houdini.exe`, not only `hython`) on a Windows machine with no GPU, such as a non-GPU cloud instance. You need it to test anything that exists only in the UI: the Deadline Cloud Python panel in the Parameters pane, Qt widgets, or pane hooks. `hython` and the unit and integration tests don't need any of this.

Verified with Houdini 20.5.613 on Windows Server 2022, on an instance with 8 vCPUs and 32 GB of memory.

## Why it doesn't just work

Two things stop `houdini.exe` from showing its UI on such a machine. Both must be fixed:

1. **No OpenGL 4.x.** Houdini draws its whole interface with OpenGL. Without a GPU, Windows only has the Microsoft Basic Display Adapter, which offers OpenGL 1.1. Houdini takes a license and then hangs, with no window.
2. **No desktop session.** A process started by a remote-command service or a `SYSTEM` scheduled task runs in session 0, which has no interactive desktop. The UI never starts there, even with working OpenGL.

On top of that, Houdini shows a blocking dialog when Vulkan isn't available (step 5).

Mesa's software renderer is not supported by SideFX. It is fine for UI and panel logic, and far too slow for viewport or render work. Use a GPU machine for those.

## Step 1: Install and license Houdini

Install Houdini as usual (`C:\Program Files\Side Effects Software\Houdini <VERSION>\`) and point the license client at your license server:

```powershell
& "C:\Program Files\Side Effects Software\Houdini Server\hserver.exe" -S <license server>
& "C:\Program Files\Side Effects Software\Houdini <VERSION>\bin\hython.exe" -c "import hou; print(hou.applicationVersionString())"
```

`hython` printing the version means the license works. `houdini.exe` still hangs at this point.

## Step 2: Get Mesa3D (software OpenGL)

Get a prebuilt 64-bit Windows (MSVC) build of Mesa3D from a source your team trusts. Its `llvmpipe` driver gives OpenGL 4.6 on the CPU. You need its x64 `opengl32.dll`, `libgallium_wgl.dll`, `libEGL.dll`, `libGLESv2.dll`, and `dxil.dll`.

If the build comes as a `.7z` archive that uses the BCJ2 filter, Windows `tar.exe` and the `py7zr` Python package can't extract it. Use the 7-Zip command-line tool (`7zr.exe` or `7z.exe`):

```powershell
$work = "C:\houdini-cpu"
New-Item -ItemType Directory -Force "$work\mesa" | Out-Null
# Put the Mesa archive at $work\mesa\mesa.7z and the 7-Zip command-line tool at $work\7zr.exe first.
Push-Location "$work\mesa"
& "$work\7zr.exe" x -y mesa.7z 'x64\*'
Pop-Location
Test-Path "$work\mesa\x64\opengl32.dll"   # True
```

## Step 3: Load Mesa for Houdini only

Windows looks for a DLL in the program's own folder before `System32`, so putting Mesa's `opengl32.dll` next to `houdini.exe` makes Houdini use it. Don't copy it into the Houdini install or `System32`, which would change every program. Make a private Houdini folder instead: directory junctions to the real install's folders, hard links to the real files in `bin`, and Mesa's DLLs added to that `bin`. Junctions and hard links take no extra disk space, and deleting them never touches the real install.

```powershell
$real = "C:\Program Files\Side Effects Software\Houdini <VERSION>"
$hfs  = "C:\houdini-cpu\hfs"
$mesa = "C:\houdini-cpu\mesa\x64"
$mesaDlls = 'opengl32.dll', 'libgallium_wgl.dll', 'libEGL.dll', 'libGLESv2.dll', 'dxil.dll'
New-Item -ItemType Directory -Force "$hfs\bin" | Out-Null
foreach ($d in Get-ChildItem $real -Directory) {
    if ($d.Name -ne 'bin') { cmd /c mklink /J "$hfs\$($d.Name)" "$($d.FullName)" | Out-Null }
}
foreach ($f in Get-ChildItem $real -File) { Copy-Item $f.FullName "$hfs\$($f.Name)" }
foreach ($d in Get-ChildItem "$real\bin" -Directory) { cmd /c mklink /J "$hfs\bin\$($d.Name)" "$($d.FullName)" | Out-Null }
foreach ($f in Get-ChildItem "$real\bin" -File) {
    # Never hard-link a name Mesa replaces: copying onto a hard link would overwrite the real file.
    if ($mesaDlls -notcontains $f.Name) { cmd /c mklink /H "$hfs\bin\$($f.Name)" "$($f.FullName)" | Out-Null }
}
foreach ($n in $mesaDlls) {
    Remove-Item -Force "$hfs\bin\$n" -ErrorAction SilentlyContinue   # drops a link left by an earlier run
    Copy-Item "$mesa\$n" "$hfs\bin\$n"
}
```

Hard links need the private folder on the same drive as the Houdini install. A hard link shares its data with the real file, so never write to a linked file in the private `bin`: the snippet leaves Mesa's names unlinked, and removes any such link before copying Mesa's DLL in its place.

Start Houdini from the private folder, with Mesa's CPU driver selected:

```powershell
$env:GALLIUM_DRIVER = "llvmpipe"
& "C:\houdini-cpu\hfs\bin\houdini.exe" -foreground
```

Check it with Houdini's GPU report, run from the private `bin` (it needs no desktop session):

```powershell
$env:GALLIUM_DRIVER = "llvmpipe"
& "C:\houdini-cpu\hfs\bin\hgpuinfo.exe" -g
```

It should report `OpenGL Vendor: Mesa`, `OpenGL Renderer: llvmpipe (...)`, and `OpenGL Version: 4.6 ... Mesa <version>`.

## Step 4: Run Houdini in a logged-on desktop session

The simplest way is to connect over RDP, log on, and start Houdini there. If you need to start Houdini from a script on a remote machine, set up a desktop session that stays logged on, and start Houdini in it:

1. Turn on Windows auto-logon for a local test user, then reboot once. Windows then logs that user on to the console at every boot.

   ```powershell
   $k = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon'
   Set-ItemProperty $k -Name AutoAdminLogon    -Value '1' -Type String
   Set-ItemProperty $k -Name DefaultUserName   -Value '<test user>' -Type String
   Set-ItemProperty $k -Name DefaultDomainName -Value $env:COMPUTERNAME -Type String
   Set-ItemProperty $k -Name DefaultPassword   -Value '<that user''s password>' -Type String
   Restart-Computer
   ```

   `DefaultPassword` is stored in plain text in the registry. Do this only on a disposable test machine, never pass the password on a command line that gets logged, and undo it when you're done (see "Clean up").

2. Start Houdini in that user's session with a one-off scheduled task whose principal is that user with an interactive logon. A `SYSTEM` task runs in session 0 and doesn't work.

   ```powershell
   $cmd = '$env:GALLIUM_DRIVER = ''llvmpipe''; & ''C:\houdini-cpu\hfs\bin\houdini.exe'' -foreground'
   $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -Command `"$cmd`""
   $principal = New-ScheduledTaskPrincipal -UserId '<test user>' -LogonType Interactive -RunLevel Highest
   Register-ScheduledTask -TaskName 'houdini-ui' -Action $action -Principal $principal -Force | Out-Null
   Start-ScheduledTask -TaskName 'houdini-ui'
   # ... when done:
   Unregister-ScheduledTask -TaskName 'houdini-ui' -Confirm:$false
   ```

   The license client must also reach the license server from that session. If `hserver -S` was set for another account, run it once as the test user too.

## Step 5: Dismiss the Vulkan dialog

Without a GPU, Houdini shows a modal dialog titled "Houdini Error" that says "Vulkan could not be initialized. Falling back to OpenGL." The UI waits until someone clicks OK. Interactively, click it. For an unattended run, a small watcher can press that dialog's button and leave every other dialog alone:

```powershell
Add-Type @'
using System; using System.Text; using System.Runtime.InteropServices; using System.Collections.Generic;
public static class HoudiniVulkanDialog {
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc f, IntPtr l);
  [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr p, EnumProc f, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  static string Txt(IntPtr h) { var t = new StringBuilder(1024); GetWindowText(h, t, 1024); return t.ToString(); }
  static string Cls(IntPtr h) { var t = new StringBuilder(256); GetClassName(h, t, 256); return t.ToString(); }
  // Press OK on the Vulkan fallback dialog of process `pid`. Returns true if it pressed it.
  public static bool Dismiss(uint pid) { bool done = false;
    EnumWindows((h, l) => { uint p; GetWindowThreadProcessId(h, out p);
      if (p != pid || !IsWindowVisible(h) || Cls(h) != "#32770" || Txt(h) != "Houdini Error") return true;
      var texts = new List<string>(); IntPtr button = IntPtr.Zero;
      EnumChildWindows(h, (c, l2) => { if (Cls(c) == "Button" && button == IntPtr.Zero) button = c;
        else if (Txt(c).Length > 0) texts.Add(Txt(c)); return true; }, IntPtr.Zero);
      if (String.Join(" ", texts).Contains("Vulkan could not be initialized") && button != IntPtr.Zero) {
        SendMessage(button, 0x00F5 /* BM_CLICK */, IntPtr.Zero, IntPtr.Zero); done = true; }
      return true; }, IntPtr.Zero);
    return done; } }
'@
$env:GALLIUM_DRIVER = "llvmpipe"
$proc = Start-Process -FilePath "C:\houdini-cpu\hfs\bin\houdini.exe" -ArgumentList "-foreground" -PassThru
while (-not $proc.HasExited) {
    Start-Sleep 3
    if ([HoudiniVulkanDialog]::Dismiss([uint32]$proc.Id)) { Write-Output "Vulkan dialog dismissed" }
}
```

This must run in the same desktop session as Houdini (step 4), because a session can't see another session's windows.

## Clean up

On a machine you keep, undo the changes when you're done:

```powershell
# Auto-logon
$k = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon'
Set-ItemProperty $k -Name AutoAdminLogon -Value '0' -Type String
foreach ($n in 'DefaultPassword', 'DefaultUserName', 'DefaultDomainName') { Remove-ItemProperty $k -Name $n -ErrorAction SilentlyContinue }
# Private Houdini folder: remove the junctions with rmdir first, so nothing follows them into the real install
Get-ChildItem C:\houdini-cpu\hfs, C:\houdini-cpu\hfs\bin -Directory | Where-Object LinkType -eq 'Junction' | ForEach-Object { cmd /c rmdir "$($_.FullName)" }
Remove-Item -Recurse -Force C:\houdini-cpu
```

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `houdini.exe` takes a license, then hangs with no window | No OpenGL 4.x, or no desktop session | Steps 3 and 4 |
| Still hangs with Mesa in place | Started from session 0 (remote command or `SYSTEM` task) | Step 4 |
| UI waits on "Houdini Error: Vulkan could not be initialized" | No Vulkan without a GPU | Step 5 |
| OpenGL info still shows the Basic Display Adapter | Houdini started from the real install, not the private folder | Start `C:\houdini-cpu\hfs\bin\houdini.exe` |
| `7zr` or `tar` errors on the Mesa archive | `tar.exe` and `py7zr` don't support BCJ2 | Use 7-Zip (step 2) |
| `mklink /H` fails | Private folder on another drive | Keep it on the same drive as Houdini |
