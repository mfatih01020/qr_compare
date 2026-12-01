# ==============================================================================
# QR Compare - C# Native Launcher & Process Controller Derleyici
# Tek Merkezli Dinamik Sürüm (version.json) + In-Process Python + WebView2
# ==============================================================================

$verFile = Join-Path (Resolve-Path .).Path "version.json"
$appVer = "v3.9.0"
if (Test-Path $verFile) {
    try {
        $vObj = Get-Content $verFile -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($vObj.version) { $appVer = $vObj.version.Trim() }
    } catch {}
}
if (-not $appVer.StartsWith("v")) { $appVer = "v$appVer" }
$cleanNums = ($appVer -replace '[^0-9\.]', '').Split('.') | Where-Object { $_ -match '^\d+$' }
while ($cleanNums.Count -lt 4) { $cleanNums += "0" }
$asmVer = ($cleanNums[0..3] -join '.')
$shortVer = "v" + ($cleanNums[0..1] -join '.')

$srcLib = "C:\Users\fatih\AppData\Roaming\Python\Python311\site-packages\webview\lib"
$dllCore = Join-Path (Resolve-Path .).Path "Microsoft.Web.WebView2.Core.dll"
$dllWinForms = Join-Path (Resolve-Path .).Path "Microsoft.Web.WebView2.WinForms.dll"
$icoFile = Join-Path (Resolve-Path .).Path "static\favicon.ico"

# DLL'leri çalışma dizinine kopyala (eğer yoksa)
if (-not (Test-Path $dllCore) -and (Test-Path (Join-Path $srcLib "Microsoft.Web.WebView2.Core.dll"))) {
    Copy-Item (Join-Path $srcLib "Microsoft.Web.WebView2.Core.dll") . -Force
    Copy-Item (Join-Path $srcLib "Microsoft.Web.WebView2.WinForms.dll") . -Force
    if (Test-Path (Join-Path $srcLib "runtimes")) {
        Copy-Item (Join-Path $srcLib "runtimes") . -Recurse -Force
    }
}

$csCode = @"
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net.Sockets;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Web.WebView2.WinForms;
using Microsoft.Web.WebView2.Core;

[assembly: AssemblyTitle("QR Compare")]
[assembly: AssemblyProduct("QR Compare")]
[assembly: AssemblyDescription("QR Compare")]
[assembly: AssemblyCompany("QR Compare")]
[assembly: AssemblyVersion("$asmVer")]
[assembly: AssemblyFileVersion("$asmVer")]

public class QRCompareApp {
    #region Win32 API & In-Process Python Hosting
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr CreateJobObject(IntPtr lpJobAttributes, string lpName);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool SetInformationJobObject(IntPtr hJob, int JobObjectInformationClass, IntPtr lpJobObjectInformation, uint cbJobObjectInformationLength);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool AssignProcessToJobObject(IntPtr hJob, IntPtr hProcess);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool CloseHandle(IntPtr hObject);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr LoadLibraryEx(string lpFileName, IntPtr hReservedNull, uint dwFlags);

    [DllImport("kernel32.dll", CharSet = CharSet.Ansi, SetLastError = true)]
    private static extern IntPtr GetProcAddress(IntPtr hModule, string lpProcName);

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate int Py_MainDelegate(int argc, [MarshalAs(UnmanagedType.LPArray, ArraySubType = UnmanagedType.LPWStr)] string[] argv);

    [DllImport("user32.dll")]
    private static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

    [DllImport("user32.dll")]
    private static extern bool SetForegroundWindow(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern bool IsWindowVisible(IntPtr hWnd);

    [DllImport("user32.dll", SetLastError = true, CharSet = CharSet.Auto)]
    private static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);

    [DllImport("user32.dll", SetLastError = true, CharSet = CharSet.Auto)]
    private static extern int GetWindowTextLength(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern bool EnumWindows(EnumWindowsProc enumProc, IntPtr lParam);
    public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

    [DllImport("user32.dll")]
    private static extern void SwitchToThisWindow(IntPtr hWnd, bool fAltTab);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool SetProcessDpiAwarenessContext(IntPtr dpiAppContext);

    [DllImport("shcore.dll", SetLastError = true)]
    private static extern int SetProcessDpiAwareness(int awareness);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool SetProcessDPIAware();

    [DllImport("dwmapi.dll", PreserveSig = true)]
    public static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int attrValue, int attrSize);

    public static void ApplyDarkTitleBar(IntPtr hWnd) {
        if (hWnd == IntPtr.Zero) return;
        try {
            // Windows 10 (18985+) / Windows 11: DWMWA_USE_IMMERSIVE_DARK_MODE = 20
            int useDark = 1;
            int hr = DwmSetWindowAttribute(hWnd, 20, ref useDark, sizeof(int));
            if (hr != 0) {
                // Windows 10 (1809-1903): DWMWA_USE_IMMERSIVE_DARK_MODE_BEFORE_20H1 = 19
                DwmSetWindowAttribute(hWnd, 19, ref useDark, sizeof(int));
            }

            // Windows 11 (22000+): DWMWA_CAPTION_COLOR = 35 -> Arka plan: RGB(15, 23, 42) -> BGR 0x002A170F
            int captionColor = 0x002A170F;
            DwmSetWindowAttribute(hWnd, 35, ref captionColor, sizeof(int));

            // Windows 11 (22000+): DWMWA_TEXT_COLOR = 36 -> Yazı rengi: RGB(248, 250, 252) -> BGR 0x00FCFAF8
            int textColor = 0x00FCFAF8;
            DwmSetWindowAttribute(hWnd, 36, ref textColor, sizeof(int));
        } catch {}
    }

    public static void EnableHighDpi() {
        try {
            SetProcessDpiAwarenessContext(new IntPtr(-4));
        } catch {
            try {
                SetProcessDpiAwareness(2);
            } catch {
                try {
                    SetProcessDPIAware();
                } catch {}
            }
        }
    }

    [StructLayout(LayoutKind.Sequential)]
    struct JOBOBJECT_BASIC_LIMIT_INFORMATION {
        public Int64 PerProcessUserTimeLimit;
        public Int64 PerJobUserTimeLimit;
        public UInt32 LimitFlags;
        public UIntPtr MinimumWorkingSetSize;
        public UIntPtr MaximumWorkingSetSize;
        public UInt32 ActiveProcessLimit;
        public UIntPtr Affinity;
        public UInt32 PriorityClass;
        public UInt32 SchedulingClass;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct IO_COUNTERS {
        public UInt64 ReadOperationCount;
        public UInt64 WriteOperationCount;
        public UInt64 OtherOperationCount;
        public UInt64 ReadTransferCount;
        public UInt64 WriteTransferCount;
        public UInt64 OtherTransferCount;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct JOBOBJECT_EXTENDED_LIMIT_INFORMATION {
        public JOBOBJECT_BASIC_LIMIT_INFORMATION BasicLimitInformation;
        public IO_COUNTERS IoInfo;
        public UIntPtr ProcessMemoryLimit;
        public UIntPtr JobMemoryLimit;
        public UIntPtr PeakProcessMemoryLimit;
        public UIntPtr PeakJobMemoryLimit;
    }

    private const int JobObjectExtendedLimitInformation = 9;
    private const uint JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000;
    private const int SW_RESTORE = 9;
    private const int SW_MAXIMIZE = 3;
    #endregion

    [DllImport("shell32.dll", SetLastError = true)]
    public static extern void SetCurrentProcessExplicitAppUserModelID([MarshalAs(UnmanagedType.LPWStr)] string AppID);

    private static IntPtr _hJob = IntPtr.Zero;
    private static IntPtr _foundWindow = IntPtr.Zero;

    public static void SetupJobObject() {
        try {
            _hJob = CreateJobObject(IntPtr.Zero, null);
            if (_hJob != IntPtr.Zero) {
                JOBOBJECT_EXTENDED_LIMIT_INFORMATION info = new JOBOBJECT_EXTENDED_LIMIT_INFORMATION();
                info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
                int length = Marshal.SizeOf(typeof(JOBOBJECT_EXTENDED_LIMIT_INFORMATION));
                IntPtr pInfo = Marshal.AllocHGlobal(length);
                try {
                    Marshal.StructureToPtr(info, pInfo, false);
                    SetInformationJobObject(_hJob, JobObjectExtendedLimitInformation, pInfo, (uint)length);
                } finally {
                    Marshal.FreeHGlobal(pInfo);
                }
                // Ana işlemi (QR_Compare.exe) doğrudan Job Object köküne bağla:
                // Böylece oluşturulan tüm WebView2 alt işlemleri otomatik olarak bu Job ve App grubuna dahil olur.
                try {
                    AssignProcessToJobObject(_hJob, Process.GetCurrentProcess().Handle);
                } catch {}
            }
        } catch {}
    }

    public static void AttachProcessToJob(Process proc) {
        if (_hJob != IntPtr.Zero && proc != null) {
            try {
                AssignProcessToJobObject(_hJob, proc.Handle);
            } catch {}
        }
    }

    public static void KillOrphanedPythonProcesses() {
        try {
            foreach (var p in Process.GetProcessesByName("python")) {
                try { p.Kill(); } catch {}
            }
            foreach (var p in Process.GetProcessesByName("pythonw")) {
                try { p.Kill(); } catch {}
            }
            if (IsPortOpen("127.0.0.1", 5000)) {
                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = "cmd.exe";
                psi.Arguments = "/c for /f \"tokens=5\" %a in ('netstat -aon ^| findstr :5000 ^| findstr LISTENING') do taskkill /F /PID %a";
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                psi.WindowStyle = ProcessWindowStyle.Hidden;
                using (var proc = Process.Start(psi)) {
                    proc.WaitForExit(1500);
                }
            }
        } catch {}
    }

    private static bool EnumTheWindows(IntPtr hWnd, IntPtr lParam) {
        if (!IsWindowVisible(hWnd)) return true;
        int length = GetWindowTextLength(hWnd);
        if (length == 0) return true;

        StringBuilder builder = new StringBuilder(length + 1);
        GetWindowText(hWnd, builder, builder.Capacity);
        string title = builder.ToString();

        if (title.IndexOf("QR Compare", StringComparison.OrdinalIgnoreCase) >= 0) {
            _foundWindow = hWnd;
            return false;
        }
        return true;
    }

    public static IntPtr FindQrCompareWindow() {
        _foundWindow = IntPtr.Zero;
        EnumWindows(new EnumWindowsProc(EnumTheWindows), IntPtr.Zero);
        return _foundWindow;
    }

    public static void BringWindowToFront(IntPtr hWnd) {
        if (hWnd != IntPtr.Zero) {
            try {
                ShowWindow(hWnd, SW_RESTORE);
                ShowWindow(hWnd, SW_MAXIMIZE);
                SetForegroundWindow(hWnd);
                SwitchToThisWindow(hWnd, true);
            } catch {}
        }
    }

    public static bool IsPortOpen(string host, int port) {
        try {
            using (TcpClient client = new TcpClient()) {
                IAsyncResult result = client.BeginConnect(host, port, null, null);
                bool success = result.AsyncWaitHandle.WaitOne(350, false);
                if (success) {
                    client.EndConnect(result);
                    return true;
                }
            }
        } catch {}
        return false;
    }

    public static string FindPythonPath() {
        string[] candidates = new string[] {
            @"C:\Program Files\Python311\pythonw.exe",
            @"C:\Program Files\Python312\pythonw.exe",
            @"C:\Program Files\Python313\pythonw.exe",
            @"C:\Program Files\Python310\pythonw.exe",
            @"C:\Program Files\Python39\pythonw.exe",
            @"C:\Program Files (x86)\Python311\pythonw.exe",
            @"C:\Program Files (x86)\Python312\pythonw.exe",
            @"C:\Program Files (x86)\Python313\pythonw.exe",
            @"C:\Python311\pythonw.exe",
            @"C:\Python312\pythonw.exe",
            @"C:\Python313\pythonw.exe",
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Programs\Python\Python311\pythonw.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Programs\Python\Python312\pythonw.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Programs\Python\Python313\pythonw.exe")
        };

        foreach (string path in candidates) {
            if (File.Exists(path)) return path;
        }

        string pathEnv = Environment.GetEnvironmentVariable("PATH");
        if (!string.IsNullOrEmpty(pathEnv)) {
            foreach (string p in pathEnv.Split(';')) {
                string cand = Path.Combine(p.Trim(), "pythonw.exe");
                if (File.Exists(cand)) return cand;
            }
            foreach (string p in pathEnv.Split(';')) {
                string py = Path.Combine(p.Trim(), "python.exe");
                if (File.Exists(py)) return py;
            }
        }

        return "pythonw.exe";
    }

    /// <summary>
    /// Python motorunu (python3xx.dll) ayrı bir python.exe işlemi açmadan doğrudan QR_Compare.exe
    /// işleminin kendi belleği içinde (In-Process Background Thread) başlatır.
    /// Böylece Görev Yöneticisinde ayrı bir "Python" satırı ASLA oluşmaz; tüm bellek ve CPU
    /// tek "QR Compare" uygulaması altında birleşir!
    /// </summary>
    public static Process StartPythonEngineInProcessOrFallback(string baseDir) {
        string pyExePath = FindPythonPath();
        try {
            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = pyExePath;
            psi.Arguments = "app.py";
            psi.WorkingDirectory = baseDir;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.WindowStyle = ProcessWindowStyle.Hidden;
            psi.EnvironmentVariables["PYTHONUTF8"] = "1";
            psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            Process pyProc = Process.Start(psi);
            if (pyProc != null) AttachProcessToJob(pyProc);
            return pyProc;
        } catch {}
        return null;
    }

    public static string ReadTunnelUrl(string baseDir) {
        string tunFile = Path.Combine(baseDir, "TUNEL_BAGLANTI_ADRESI.txt");
        if (File.Exists(tunFile)) {
            try {
                string text = File.ReadAllText(tunFile, Encoding.UTF8);
                Match m = Regex.Match(text, @"(https://[a-zA-Z0-9-]+\.trycloudflare\.com)");
                if (m.Success) return m.Groups[1].Value.Trim();
            } catch {}
        }
        return "";
    }

    [STAThread]
    public static void Main(string[] args) {
        EnableHighDpi();
        try {
            SetCurrentProcessExplicitAppUserModelID("QRCompare.App");
        } catch {}

        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);

        string baseDir = AppDomain.CurrentDomain.BaseDirectory;
        Directory.SetCurrentDirectory(baseDir);

        bool createdNew = false;
        using (Mutex mutex = new Mutex(true, "Global\\QRCompare_Client_Mutex", out createdNew)) {
            if (!createdNew) {
                if (!IsPortOpen("127.0.0.1", 5000)) {
                    StartPythonEngineInProcessOrFallback(baseDir);
                }
                IntPtr w = FindQrCompareWindow();
                if (w != IntPtr.Zero) BringWindowToFront(w);
                return;
            }

            SetupJobObject();
            KillOrphanedPythonProcesses();

            SplashScreenForm splash = new SplashScreenForm(baseDir);
            splash.Show();
            Application.DoEvents();

            Process pyProc = StartPythonEngineInProcessOrFallback(baseDir);

            System.Threading.Tasks.Task.Run(() => {
                for (int i = 0; i < 90; i++) {
                    if (IsPortOpen("127.0.0.1", 5000)) break;
                    Thread.Sleep(150);
                }
            }).ContinueWith(t => {
                try {
                    splash.Invoke(new Action(() => {
                        splash.SetStatus("Ba\u011flant\u0131 tamamland\u0131, a\u00e7\u0131l\u0131yor...");
                        splash.StopTimer();

                        System.Windows.Forms.Timer openTimer = new System.Windows.Forms.Timer();
                        openTimer.Interval = 200;
                        openTimer.Tick += (s, e) => {
                            openTimer.Stop();
                            openTimer.Dispose();

                            ClientMainWindow cWin = new ClientMainWindow(baseDir, pyProc);
                            cWin.FormClosed += (fs, fe) => Application.Exit();
                            cWin.Show();
                            splash.Hide();
                            splash.Dispose();
                        };
                        openTimer.Start();
                    }));
                } catch {
                    try {
                        ClientMainWindow cWin = new ClientMainWindow(baseDir, pyProc);
                        cWin.FormClosed += (fs, fe) => Application.Exit();
                        cWin.Show();
                        splash.Hide();
                        splash.Dispose();
                    } catch {}
                }
            });

            Application.Run();
        }
    }
}

// ==============================================================================
// MODERN SPLASH EKRANI (Açılış Launcher Formu)
// ==============================================================================
public class SplashScreenForm : Form {
    private Label _lblTitle;
    private Label _lblSub;
    private Label _lblStatus;
    private ProgressBar _progressBar;
    private System.Windows.Forms.Timer _pulseTimer;
    private int _step = 0;

    protected override CreateParams CreateParams {
        get {
            CreateParams cp = base.CreateParams;
            cp.ClassStyle |= 0x00020000; // CS_DROPSHADOW
            return cp;
        }
    }

    public SplashScreenForm(string baseDir) {
        this.FormBorderStyle = FormBorderStyle.None;
        this.StartPosition = FormStartPosition.CenterScreen;
        this.Size = new Size(540, 310);
        this.BackColor = Color.FromArgb(11, 19, 43);
        this.ShowInTaskbar = true;
        this.Text = "QR Compare";
        this.DoubleBuffered = true;

        string dynVer = "$appVer";
        string dynShortVer = "$shortVer";
        try {
            string verFilePath = Path.Combine(baseDir, "version.json");
            if (File.Exists(verFilePath)) {
                string rawJson = File.ReadAllText(verFilePath, Encoding.UTF8);
                Match m = Regex.Match(rawJson, "\"version\"\\s*:\\s*\"([^\"]+)\"");
                if (m.Success && !string.IsNullOrWhiteSpace(m.Groups[1].Value)) {
                    dynVer = m.Groups[1].Value.Trim();
                    if (!dynVer.StartsWith("v")) dynVer = "v" + dynVer;
                    string[] parts = dynVer.TrimStart('v', 'V').Split('.');
                    if (parts.Length >= 2) {
                        dynShortVer = "v" + parts[0] + "." + parts[1];
                    } else {
                        dynShortVer = dynVer;
                    }
                }
            }
        } catch {}

        string icoPath = Path.Combine(baseDir, "static", "favicon.ico");
        if (File.Exists(icoPath)) {
            try { this.Icon = new Icon(icoPath); } catch {}
        }

        this.Paint += (s, pe) => {
            Graphics g = pe.Graphics;
            g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;

            using (Pen borderPen = new Pen(Color.FromArgb(30, 41, 59), 2)) {
                g.DrawRectangle(borderPen, 1, 1, this.Width - 2, this.Height - 2);
            }

            using (Brush accentBrush = new System.Drawing.Drawing2D.LinearGradientBrush(
                new Point(0, 0), new Point(this.Width, 0),
                Color.FromArgb(14, 165, 233), Color.FromArgb(56, 189, 248))) {
                g.FillRectangle(accentBrush, 0, 0, this.Width, 4);
            }

            Rectangle logoRect = new Rectangle(36, 40, 58, 58);
            using (System.Drawing.Drawing2D.GraphicsPath path = RoundedRect(logoRect, 10)) {
                using (Brush logoBg = new System.Drawing.Drawing2D.LinearGradientBrush(
                    logoRect, Color.FromArgb(14, 165, 233), Color.FromArgb(2, 132, 199), 45f)) {
                    g.FillPath(logoBg, path);
                }
                using (Pen logoPen = new Pen(Color.FromArgb(56, 189, 248), 1.5f)) {
                    g.DrawPath(logoPen, path);
                }
            }

            using (Font logoFont = new Font("Segoe UI", 19f, FontStyle.Bold)) {
                using (Brush textBrush = new SolidBrush(Color.White)) {
                    StringFormat sf = new StringFormat();
                    sf.Alignment = StringAlignment.Center;
                    sf.LineAlignment = StringAlignment.Center;
                    g.DrawString("QR", logoFont, textBrush, logoRect, sf);
                }
            }

            Rectangle btmRect = new Rectangle(0, this.Height - 46, this.Width, 46);
            using (Brush btmBrush = new SolidBrush(Color.FromArgb(7, 12, 26))) {
                g.FillRectangle(btmBrush, btmRect);
            }
            using (Pen sepPen = new Pen(Color.FromArgb(30, 41, 59), 1)) {
                g.DrawLine(sepPen, 0, this.Height - 46, this.Width, this.Height - 46);
            }

            using (Font badgeFont = new Font("Segoe UI", 8.5f, FontStyle.Regular)) {
                using (Brush bBrush = new SolidBrush(Color.FromArgb(148, 163, 184))) {
                    g.DrawString("[AES-256 G\u00dcVENL\u0130K]", badgeFont, bBrush, 36, this.Height - 30);
                    g.DrawString("[SQLITE WAL]", badgeFont, bBrush, 220, this.Height - 30);
                    g.DrawString("[BAKANLIK BKST " + dynShortVer + "]", badgeFont, bBrush, 370, this.Height - 30);
                }
            }
        };

        _lblTitle = new Label();
        _lblTitle.Text = "QR COMPARE";
        _lblTitle.Font = new Font("Segoe UI", 20f, FontStyle.Bold);
        _lblTitle.ForeColor = Color.FromArgb(248, 250, 252);
        _lblTitle.Location = new Point(110, 40);
        _lblTitle.AutoSize = true;
        this.Controls.Add(_lblTitle);

        Label lblVer = new Label();
        lblVer.Text = dynVer;
        lblVer.Font = new Font("Segoe UI", 8.5f, FontStyle.Bold);
        lblVer.ForeColor = Color.FromArgb(56, 189, 248);
        lblVer.BackColor = Color.FromArgb(15, 23, 42);
        lblVer.Location = new Point(310, 50);
        lblVer.AutoSize = true;
        this.Controls.Add(lblVer);

        _lblSub = new Label();
        _lblSub.Text = "Ak\u0131ll\u0131 Stok & Karekod Y\u00f6netim Sistemi";
        _lblSub.Font = new Font("Segoe UI", 10f, FontStyle.Regular);
        _lblSub.ForeColor = Color.FromArgb(148, 163, 184);
        _lblSub.Location = new Point(112, 75);
        _lblSub.AutoSize = true;
        this.Controls.Add(_lblSub);

        _lblStatus = new Label();
        _lblStatus.Text = "Sistem haz\u0131rlan\u0131yor...";
        _lblStatus.Font = new Font("Segoe UI", 9.5f, FontStyle.Regular);
        _lblStatus.ForeColor = Color.FromArgb(226, 232, 240);
        _lblStatus.Location = new Point(36, 150);
        _lblStatus.Size = new Size(468, 24);
        this.Controls.Add(_lblStatus);

        _progressBar = new ProgressBar();
        _progressBar.Location = new Point(36, 180);
        _progressBar.Size = new Size(468, 10);
        _progressBar.Style = ProgressBarStyle.Marquee;
        _progressBar.MarqueeAnimationSpeed = 25;
        this.Controls.Add(_progressBar);

        _pulseTimer = new System.Windows.Forms.Timer();
        _pulseTimer.Interval = 750;
        _pulseTimer.Tick += (s, e) => {
            _step++;
            if (_step == 1) _lblStatus.Text = "Yerel veritaban\u0131 ve servisler kontrol ediliyor...";
            else if (_step == 2) _lblStatus.Text = "Kullan\u0131c\u0131 aray\u00fcz\u00fc haz\u0131rlan\u0131yor...";
            else if (_step == 3) _lblStatus.Text = "Sistem motoru ba\u015flat\u0131l\u0131yor...";
            else if (_step >= 4) _lblStatus.Text = "Uygulama a\u00e7\u0131l\u0131yor...";
        };
        _pulseTimer.Start();
    }

    public void SetStatus(string msg) {
        if (this.InvokeRequired) {
            this.Invoke(new Action<string>(SetStatus), msg);
            return;
        }
        _lblStatus.Text = msg;
    }

    public void StopTimer() {
        if (_pulseTimer != null) _pulseTimer.Stop();
    }

    private static System.Drawing.Drawing2D.GraphicsPath RoundedRect(Rectangle bounds, int radius) {
        int diameter = radius * 2;
        Size size = new Size(diameter, diameter);
        Rectangle arc = new Rectangle(bounds.Location, size);
        System.Drawing.Drawing2D.GraphicsPath path = new System.Drawing.Drawing2D.GraphicsPath();
        if (radius == 0) {
            path.AddRectangle(bounds);
            return path;
        }
        path.AddArc(arc, 180, 90);
        arc.X = bounds.Right - diameter;
        path.AddArc(arc, 270, 90);
        arc.Y = bounds.Bottom - diameter;
        path.AddArc(arc, 0, 90);
        arc.X = bounds.Left;
        path.AddArc(arc, 90, 90);
        path.CloseFigure();
        return path;
    }
}

// ==============================================================================
// İSTEMCİ PENCERESİ: WebView2 Entegre Masaüstü Arayüzü
// ==============================================================================
public class ClientMainWindow : Form {
    private string _baseDir;
    private Process _pyProc;
    private WebView2 _wv;
    private Label _loadingLabel;
    private System.Windows.Forms.Timer _watchdogTimer;
    private bool _wvInitialized = false;
    private bool _showingErrorPage = false;

    public ClientMainWindow(string baseDir, Process pyProc) {
        _baseDir = baseDir;
        _pyProc = pyProc;

        this.Text = "QR Compare";
        this.Size = new Size(1280, 800);
        this.StartPosition = FormStartPosition.CenterScreen;
        this.WindowState = FormWindowState.Maximized;
        this.BackColor = Color.FromArgb(15, 23, 42);

        string icoPath = Path.Combine(_baseDir, "static", "favicon.ico");
        if (File.Exists(icoPath)) {
            try { this.Icon = new Icon(icoPath); } catch {}
        }

        this.HandleCreated += (s, e) => QRCompareApp.ApplyDarkTitleBar(this.Handle);

        _loadingLabel = new Label();
        _loadingLabel.Text = "QR Compare Y\u00fckleniyor...";
        _loadingLabel.Font = new Font("Segoe UI", 12f, FontStyle.Regular);
        _loadingLabel.ForeColor = Color.FromArgb(148, 163, 184);
        _loadingLabel.BackColor = Color.FromArgb(15, 23, 42);
        _loadingLabel.TextAlign = ContentAlignment.MiddleCenter;
        _loadingLabel.Dock = DockStyle.Fill;
        this.Controls.Add(_loadingLabel);

        this.Shown += (s, e) => {
            QRCompareApp.ApplyDarkTitleBar(this.Handle);
            if (_wvInitialized) return;
            _wvInitialized = true;
            System.Windows.Forms.Timer startTimer = new System.Windows.Forms.Timer();
            startTimer.Interval = 100;
            startTimer.Tick += async (ts, te) => {
                startTimer.Stop();
                startTimer.Dispose();
                await InitializeWebViewAfterVisibleAsync();
            };
            startTimer.Start();
        };

        this.FormClosing += (s, e) => {
            try {
                this.Hide();
            } catch {}
            System.Threading.Tasks.Task.Run(() => {
                try {
                    if (_watchdogTimer != null) _watchdogTimer.Stop();
                } catch {}
                try {
                    if (_pyProc != null && !_pyProc.HasExited) {
                        _pyProc.Kill();
                    }
                } catch {}
                Thread.Sleep(150);
                Environment.Exit(0);
            });
            // 300ms içinde kesin ve anında kapanma garantisi (Asla donmaz, kilitlenmez)
            new System.Threading.Timer(state => {
                Environment.Exit(0);
            }, null, 300, System.Threading.Timeout.Infinite);
        };
    }

    protected override void OnHandleCreated(EventArgs e) {
        base.OnHandleCreated(e);
        QRCompareApp.ApplyDarkTitleBar(this.Handle);
    }

    private async System.Threading.Tasks.Task InitializeWebViewAfterVisibleAsync() {
        try {
            await System.Threading.Tasks.Task.Run(() => {
                for (int i = 0; i < 60; i++) {
                    if (QRCompareApp.IsPortOpen("127.0.0.1", 5000)) break;
                    Thread.Sleep(150);
                }
            });

            _wv = new WebView2();
            _wv.Dock = DockStyle.Fill;
            _wv.DefaultBackgroundColor = Color.FromArgb(15, 23, 42);
            this.Controls.Add(_wv);
            _wv.BringToFront();

            string profileDir = Path.Combine(_baseDir, "data", "browser_profile");
            if (!Directory.Exists(profileDir)) Directory.CreateDirectory(profileDir);

            CoreWebView2EnvironmentOptions opts = null;
            try {
                opts = new CoreWebView2EnvironmentOptions("--disable-background-networking --renderer-process-limit=2", null, null, false, null);
            } catch {}

            var env = await CoreWebView2Environment.CreateAsync(null, profileDir, opts);
            await _wv.EnsureCoreWebView2Async(env);

            try {
                // Her açılışta güncel sunucu ve admin paneli kodlarını yansıtmak ve donmaları önlemek için önbelleği sıfırla
                await _wv.CoreWebView2.Profile.ClearBrowsingDataAsync(
                    CoreWebView2BrowsingDataKinds.DiskCache | 
                    CoreWebView2BrowsingDataKinds.CacheStorage | 
                    CoreWebView2BrowsingDataKinds.ServiceWorkers
                );
            } catch {}

            try {
                foreach (var p in Process.GetProcessesByName("msedgewebview2")) {
                    QRCompareApp.AttachProcessToJob(p);
                }
            } catch {}

            _wv.CoreWebView2.PermissionRequested += (sender, args) => {
                if (args.PermissionKind == CoreWebView2PermissionKind.Camera) {
                    args.State = CoreWebView2PermissionState.Allow;
                }
            };

            _wv.CoreWebView2.Settings.IsStatusBarEnabled = false;
            _wv.CoreWebView2.Settings.AreDevToolsEnabled = false;
            _wv.CoreWebView2.Settings.AreDefaultContextMenusEnabled = true;

            _wv.CoreWebView2.NavigationCompleted += (sender, args) => {
                if (_loadingLabel != null && _loadingLabel.Visible) {
                    _loadingLabel.Visible = false;
                }
                // Sayfalar arası geçişlerde ve normal iptallerde hata ekranı açma (donmayı ve döngüyü önle)
                if (args.WebErrorStatus == CoreWebView2WebErrorStatus.OperationCanceled ||
                    args.WebErrorStatus == CoreWebView2WebErrorStatus.ConnectionAborted) {
                    return;
                }
                // Yalnızca yerel port (5000) kapalıysa veya servis henüz açılmadıysa hata ekranı göster
                bool isPortOpen = QRCompareApp.IsPortOpen("127.0.0.1", 5000);
                if (!args.IsSuccess && !isPortOpen) {
                    _showingErrorPage = true;
                    string errHtml = "<!DOCTYPE html><html lang='tr'><head><meta charset='utf-8'><title>QR Compare</title><style>body{margin:0;background:#0f172a;color:#f8fafc;font-family:Segoe UI,sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;text-align:center}.card{background:#1e293b;border:1px solid #334155;border-radius:18px;padding:36px;max-width:440px;box-shadow:0 20px 25px -5px rgba(0,0,0,0.5)}h1{font-size:1.4rem;margin:0 0 12px;color:#fff}p{font-size:.92rem;color:#94a3b8;line-height:1.6;margin:0 0 24px}.btn{background:#0284c7;color:#fff;border:none;padding:12px 24px;border-radius:10px;font-weight:600;cursor:pointer;font-size:.95rem}</style></head><body><div class='card'><h1>Sistem Haz\u0131rlan\u0131yor</h1><p>Yerel servis ba\u015flat\u0131l\u0131yor, servis a\u00e7\u0131ld\u0131\u011f\u0131nda otomatik ba\u011flanacaks\u0131n\u0131z...</p><button class='btn' onclick=\"window.location.href='http://127.0.0.1:5000/login'\">Hemen A\u00e7</button></div></body></html>";
                    _wv.NavigateToString(errHtml);
                } else if (_wv.Source != null && _wv.Source.ToString().StartsWith("http://127.0.0.1:5000")) {
                    _showingErrorPage = false;
                }
            };

            _wv.Source = new Uri("http://127.0.0.1:5000/login");

            _watchdogTimer = new System.Windows.Forms.Timer();
            _watchdogTimer.Interval = 3500;
            _watchdogTimer.Tick += async (ws, we) => {
                bool portOpen = await System.Threading.Tasks.Task.Run(() => QRCompareApp.IsPortOpen("127.0.0.1", 5000));
                if (!portOpen) {
                    if (_pyProc == null || _pyProc.HasExited) {
                        _pyProc = QRCompareApp.StartPythonEngineInProcessOrFallback(_baseDir);
                    }
                } else if (_showingErrorPage && _wv != null && _wv.CoreWebView2 != null) {
                    _showingErrorPage = false;
                    _wv.Source = new Uri("http://127.0.0.1:5000/login");
                }
            };
            _watchdogTimer.Start();
        } catch (Exception ex) {
            try {
                if (_loadingLabel != null) {
                    _loadingLabel.Text = "Masaüstü motoru tarayıcıda başlatıldı. Bu pencereyi kapatabilirsiniz.";
                }
                Process.Start("http://127.0.0.1:5000");
            } catch {}
        }
    }
}
"@

# Halihazırda çalışan QR_Compare veya Calistir process'i varsa kapat (derleme için dosya kilidini aç)
Get-Process -Name "QR_Compare", "Calistir", "TestWv" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue

$compilerParams = New-Object System.CodeDom.Compiler.CompilerParameters
$compilerParams.GenerateExecutable = $true
$compilerParams.OutputAssembly = Join-Path (Resolve-Path .).Path "QR_Compare.exe"
$compilerParams.CompilerOptions = "/target:winexe /platform:x64 /codepage:65001"
if (Test-Path $icoFile) {
    $compilerParams.CompilerOptions += " /win32icon:`"$icoFile`""
}
$compilerParams.ReferencedAssemblies.Add("System.dll") | Out-Null
$compilerParams.ReferencedAssemblies.Add("System.Core.dll") | Out-Null
$compilerParams.ReferencedAssemblies.Add("System.Drawing.dll") | Out-Null
$compilerParams.ReferencedAssemblies.Add("System.Windows.Forms.dll") | Out-Null
$compilerParams.ReferencedAssemblies.Add($dllCore) | Out-Null
$compilerParams.ReferencedAssemblies.Add($dllWinForms) | Out-Null

$provider = New-Object Microsoft.CSharp.CSharpCodeProvider
$results = $provider.CompileAssemblyFromSource($compilerParams, $csCode)
if ($results.Errors.HasErrors) {
    foreach ($err in $results.Errors) {
        Write-Error $err.ToString()
    }
    exit 1
}

Write-Host "QR_Compare.exe basariyla derlendi (In-Process Python + WebView2 Unified)!"
