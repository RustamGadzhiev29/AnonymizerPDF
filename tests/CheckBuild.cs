// Exercise the actual build without launching a second interactive desktop.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

static class CheckBuild {
    const BindingFlags Internal = BindingFlags.Instance | BindingFlags.NonPublic;

    static void Capture(Window win, string path) {
        var layout=(Grid)win.FindName("Layout");
        layout.Measure(new Size(913,565));
        layout.Arrange(new Rect(0,0,913,565));
        layout.UpdateLayout();
        var picture=new RenderTargetBitmap(913,565,96,96,PixelFormats.Pbgra32);
        picture.Render(layout);
        var png=new PngBitmapEncoder();
        png.Frames.Add(BitmapFrame.Create(picture));
        using(var stream=File.Create(path))png.Save(stream);
    }

    static async Task CheckFormats(object desktop, Window win, string folder) {
        var type=desktop.GetType();
        var open=type.GetMethod("OpenInput",Internal);
        var status=(TextBlock)win.FindName("Status");
        var draft=(TextBox)win.FindName("Draft");
        var copy=(TextBox)win.FindName("Clean");
        var save=(Button)win.FindName("AudioSave");
        var check=(CheckBox)win.FindName("AudioChecked");
        await (Task)open.Invoke(desktop,new object[]{Path.Combine(folder,"scan.jpg")});
        if(((TextBlock)win.FindName("FileKind")).Text!="JPG" ||
            ((CheckBox)win.FindName("Cap")).Visibility!=Visibility.Collapsed)throw new Exception(status.Text);
        await (Task)type.GetMethod("Scan",Internal).Invoke(desktop,null);
        if(!((Button)win.FindName("Save")).IsEnabled)throw new Exception(status.Text);
        Capture(win,Path.Combine(folder,"picture-ui.png"));
        var openButton=(Button)win.FindName("Open");
        if(((FrameworkElement)openButton.Content).ActualWidth+openButton.Padding.Left+openButton.Padding.Right>openButton.ActualWidth+1)
            throw new Exception("The open button is clipped at the smallest window size.");
        foreach(string ext in new[]{"png","jpg","pdf"}) {
            string target=Path.Combine(folder,"masked."+ext);
            await (Task)type.GetMethod("Save",Internal).Invoke(desktop,new object[]{target});
            if(!File.Exists(target))throw new Exception(status.Text);
        }
        Console.WriteLine("JPG recognition, picture and PDF export OK.");
        ((Button)win.FindName("TextMode")).RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        Capture(win,Path.Combine(folder,"empty-text-ui.png"));
        const string sample="Свидетель Петров Иван Иванович подписал акт.\r\nПаспорт: 99 98 000002.\r\nПочта: demo@example.com";
        var encodings=new[]{new UTF8Encoding(false),Encoding.GetEncoding(1251),Encoding.Unicode,new UTF8Encoding(true)};
        int i=0;
        foreach(string name in new[]{"текст.txt","запись.log","заметки.md","bom.txt","input.docx"}) {
            string path=Path.Combine(folder,name);
            if(!name.EndsWith(".docx"))File.WriteAllText(path,sample,encodings[i++]);
            await (Task)open.Invoke(desktop,new object[]{path});
            if(draft.Text!=sample || save.IsEnabled || copy.Text.Length!=0 ||
                ((Button)win.FindName("Recognize")).Visibility!=Visibility.Collapsed ||
                ((UIElement)win.FindName("SpeakerPanel")).Visibility!=Visibility.Collapsed)
                throw new Exception("Text import failed for "+name+". "+status.Text);
        }
        Capture(win,Path.Combine(folder,"text-ui.png"));
        await (Task)type.GetMethod("ProcessAudio",Internal).Invoke(desktop,new object[]{false});
        if(save.IsEnabled || !copy.Text.Contains("[СКРЫТО]") || !copy.Text.Contains("подписал") ||
            copy.Text.Contains("Петров") || copy.Text.Contains("Иван") || copy.Text.Contains("000002") ||
            copy.Text.Contains("example") || draft.Text!=sample)throw new Exception("Text mask mismatch. "+status.Text);
        check.IsChecked=true;
        if(!save.IsEnabled)throw new Exception("Cannot save after review.");
        copy.Select(copy.Text.IndexOf("подписал",StringComparison.Ordinal),8);
        ((Button)win.FindName("HideText")).RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        if(save.IsEnabled || copy.Text.Contains("подписал"))throw new Exception("Manual review failed.");
        check.IsChecked=true;
        Capture(win,Path.Combine(folder,"export-ui.png"));
        string content=copy.Text;
        foreach(string ext in new[]{"txt","docx"})
            type.GetMethod("SaveAudio",Internal).Invoke(desktop,new object[]{Path.Combine(folder,"masked."+ext)});
        if(File.ReadAllText(Path.Combine(folder,"masked.txt"))!=content)throw new Exception("Unexpected TXT.");
        await (Task)open.Invoke(desktop,new object[]{Path.Combine(folder,"masked.docx")});
        if(draft.Text!=content || copy.Text.Length!=0 || save.IsEnabled || check.IsChecked==true)
            throw new Exception("DOCX roundtrip or editor reset failed.");
        foreach(string name in new[]{"empty.log","binary.txt","bad.docx"}) {
            var path=Path.Combine(folder,name);
            File.WriteAllBytes(path,name=="empty.log"?new byte[0]:new byte[]{0,1,2,3,4,5});
            await (Task)open.Invoke(desktop,new object[]{path});
            if(draft.Text!=content || ((TextBlock)win.FindName("AudioName")).Text!="masked.docx")
                throw new Exception("Invalid input replaced an open document.");
        }
        ((Button)win.FindName("AudioMode")).RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        if(draft.Text.Length!=0 || ((Button)win.FindName("Recognize")).Visibility!=Visibility.Visible)
            throw new Exception("Audio and document content mixed.");
        Console.WriteLine("TXT, LOG, MD, DOCX, text masking and review OK.");
    }

    static async Task Run(string exe, string folder, bool debug) {
        var assembly = Assembly.LoadFrom(exe);
        var mode = assembly.GetCustomAttribute<DebuggableAttribute>();
        if (assembly.EntryPoint == null || assembly.EntryPoint.DeclaringType.Name != "Desktop")
            throw new Exception("Wrong startup object.");
        if (debug && (mode == null || !mode.IsJITOptimizerDisabled || !File.Exists(Path.ChangeExtension(exe, ".pdb"))))
            throw new Exception("Debug symbols or unoptimized code missing.");
        foreach (var name in new[] {"Main.xaml", "core.py", "redaction.py", "worker.py", "speech.py", "speakers.py", "desktop_speech.py"})
            if (assembly.GetManifestResourceInfo(name) == null)
                throw new Exception("Missing embedded resource: " + name);

        var type = assembly.GetType("Desktop", true);
        var desktop = Activator.CreateInstance(type, true);
        var win = (Window)type.GetField("win", Internal).GetValue(desktop);
        if (win.FindName("About") == null) throw new Exception("About button missing.");
        var about = (Window)type.GetMethod("AboutWindow", Internal).Invoke(desktop, null);
        var version = (TextBlock)((FrameworkElement)about.Content).FindName("Version");
        if (!version.Text.Contains(FileVersionInfo.GetVersionInfo(exe).ProductVersion))
            throw new Exception("Incorrect version in About.");
        Console.WriteLine("About: " + version.Text);
        about.Close();
        var status = (TextBlock)win.FindName("Status");
        string input = Path.Combine(folder, "names_passport_scan.pdf");
        string output = Path.Combine(folder, "result.pdf");
        try {
            if(File.Exists(Path.Combine(folder,"scan.jpg")))Capture(win,Path.Combine(folder,"start-ui.png"));
            await (Task)type.GetMethod("OpenFile", Internal).Invoke(desktop, new object[]{input});
            if (File.Exists(Path.Combine(Path.GetDirectoryName(exe), "packages.txt"))) {
                var engine = type.GetField("engine", Internal).GetValue(desktop);
                var process = (Process)engine.GetType().GetField("process", Internal).GetValue(engine);
                var expected = Path.Combine(Path.GetDirectoryName(exe), @"runtime\python\python.exe");
                if (process == null || !String.Equals(process.StartInfo.FileName, expected, StringComparison.OrdinalIgnoreCase))
                    throw new Exception("Installed application did not use its included runtime.");
                Console.WriteLine("Bundled Python verified.");
            }
            if (!((Button)win.FindName("Scan")).IsEnabled) throw new Exception(status.Text);
            await (Task)type.GetMethod("Scan", Internal).Invoke(desktop, null);
            if (!((Button)win.FindName("Save")).IsEnabled) throw new Exception(status.Text);
            Console.WriteLine(((TextBlock)win.FindName("Count")).Text);
            await (Task)type.GetMethod("Save", Internal).Invoke(desktop, new object[]{output});
            if (!File.Exists(output) || new FileInfo(output).Length > new FileInfo(input).Length)
                throw new Exception(status.Text);
            Console.WriteLine("Checked {0} bytes -> {1} bytes.", new FileInfo(input).Length, new FileInfo(output).Length);
            if(File.Exists(Path.Combine(folder,"scan.jpg")))await CheckFormats(desktop,win,folder);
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
