// Exercise the actual build without launching a second interactive desktop.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;

static class CheckBuild {
    const BindingFlags Internal = BindingFlags.Instance | BindingFlags.NonPublic;

    static async Task Run(string exe, string folder, bool debug) {
        var assembly = Assembly.LoadFrom(exe);
        var mode = assembly.GetCustomAttribute<DebuggableAttribute>();
        if (assembly.EntryPoint == null || assembly.EntryPoint.DeclaringType.Name != "Desktop")
            throw new Exception("Wrong startup object.");
        if (debug && (mode == null || !mode.IsJITOptimizerDisabled || !File.Exists(Path.ChangeExtension(exe, ".pdb"))))
            throw new Exception("Debug symbols or unoptimized code missing.");
        foreach (var name in new[] {"Main.xaml", "core.py", "worker.py"})
            if (assembly.GetManifestResourceInfo(name) == null)
                throw new Exception("Missing embedded resource: " + name);

        var type = assembly.GetType("Desktop", true);
        var desktop = Activator.CreateInstance(type, true);
        var win = (Window)type.GetField("win", Internal).GetValue(desktop);
        var status = (TextBlock)win.FindName("Status");
        string input = Path.Combine(folder, "names_passport_scan.pdf");
        string output = Path.Combine(folder, "result.pdf");
        try {
            await (Task)type.GetMethod("OpenFile", Internal).Invoke(desktop, new object[]{input});
            if (!((Button)win.FindName("Scan")).IsEnabled) throw new Exception(status.Text);
            await (Task)type.GetMethod("Scan", Internal).Invoke(desktop, null);
            if (!((Button)win.FindName("Save")).IsEnabled) throw new Exception(status.Text);
            Console.WriteLine(((TextBlock)win.FindName("Count")).Text);
            await (Task)type.GetMethod("Save", Internal).Invoke(desktop, new object[]{output});
            if (!File.Exists(output) || new FileInfo(output).Length > new FileInfo(input).Length)
                throw new Exception(status.Text);
            Console.WriteLine("Checked {0} bytes -> {1} bytes.", new FileInfo(input).Length, new FileInfo(output).Length);
        } finally {
            ((IDisposable)type.GetField("engine", Internal).GetValue(desktop)).Dispose();
        }
    }

    [STAThread] static int Main(string[] args) {
        var app = new Application();
        var frame = new DispatcherFrame();
        Exception error = null;
        app.Dispatcher.InvokeAsync(async () => {
            try { await Run(args[0], args[1], args[2] == "Debug"); }
            catch (Exception e) { error = e; }
            finally { frame.Continue = false; }
        });
        Dispatcher.PushFrame(frame);
        if (error == null) return 0;
        Console.Error.WriteLine(error);
        return 1;
    }
}
