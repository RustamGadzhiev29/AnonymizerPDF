using System;
using System.IO;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

partial class Desktop {
    static void Check(bool value,string message) {
        if(!value)throw new Exception(message);
    }
    void RenderUi(string name,int width,int height) {
        var layout=Get<Grid>("Layout");
        layout.Measure(new Size(width,height));
        layout.Arrange(new Rect(0,0,width,height));
        layout.UpdateLayout();
        var bitmap=new RenderTargetBitmap(width,height,96,96,PixelFormats.Pbgra32);
        bitmap.Render(layout);
        var png=new PngBitmapEncoder();
        png.Frames.Add(BitmapFrame.Create(bitmap));
        using(var fs=File.Create(name+".png"))png.Save(fs);
    }
    async Task CheckAudio(string input) {
        try {
            SwitchMode(true);
            RenderUi("empty",1150,715);
            Check(!Btn("AudioSave").IsEnabled && !Btn("Recognize").IsEnabled,"empty");
            await OpenInput(input);
            Check(audioMode && audioLock!=null && Btn("Recognize").IsEnabled,"open");
            var first=ProcessAudio(true);
            await Task.Delay(500);
            CancelAudio();
            await first;
            Check(!busy && !hasCopy && Draft.Text.Length==0 && cancelled,"cancel");
            Console.WriteLine("Cancel OK");
            await ProcessAudio(true);
            Check(Draft.Text.StartsWith("[00:") && Draft.Text.Length>30,"ASR");
            Check(Seek.Maximum>0,"duration");
            Console.WriteLine("Transcript characters: "+Draft.Text.Length);
            player.IsMuted=true;
            PlayLine();
            await Task.Delay(1000);
            Check(player.Position.TotalSeconds>0,"local playback");
            PauseAudio();
            SetDraft(Draft.Text,new[]{new AudioAlert {start=2,end=6,label="Возможный пропуск",suggestion="Вариант для проверки"}});
            RenderUi("transcript",1100,705);
            ((Button)Alerts.Children[0]).RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            Check(playing && Draft.CaretIndex>0,"alert navigation");
            PauseAudio();
            Draft.Text="[00:00:01] Истец Иванов Иван Иванович. Паспорт 45 12 № 345678.\r\n"+
                       "[00:00:09] Документ <проверен> & принят.";
            await ProcessAudio(false);
            Check(cleanMode && !Clean.Text.Contains("Иванов") && !Clean.Text.Contains("345678")
                  && Clean.Text.Contains("[СКРЫТО]") && Clean.Text.Contains("[00:00:09]"),"mask");
            Check(Draft.Text.Contains("Иванов") && !Clean.CanUndo,"separate source");
            Check(!ExportReady,"review required");
            Check(Clean.Text.Contains("[СКРЫТО]."),"punctuation");
            Get<CheckBox>("AudioChecked").IsChecked=true;
            Clean.Select(Clean.Text.IndexOf("принят",StringComparison.Ordinal),6);
            Btn("HideText").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            Check(!ExportReady && !Clean.Text.Contains("принят"),"manual");
            Get<CheckBox>("AudioChecked").IsChecked=true;
            Check(ExportReady,"ready");
            RenderUi("copy",913,565);
            SaveAudio(Path.GetFullPath("check.txt"));
            SaveAudio(Path.GetFullPath("check.docx"));
            Check(File.ReadAllText("check.txt")==Clean.Text,"export");
            bool blocked=false;
            try {SaveAudio(Path.GetFullPath("check.txt"));}catch(IOException){blocked=true;}
            Check(blocked,"overwrite");
            SwitchMode(false);
            Check(!ExportReady && !Btn("Save").IsEnabled,"PDF isolation");
            SwitchMode(true);
            Btn("DraftTab").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            Draft.AppendText(" ");
            Btn("CleanTab").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            Check(stale && !ExportReady && !Get<CheckBox>("AudioChecked").IsEnabled,"stale");
            Console.WriteLine("Review and export OK");
        } finally {ClosePlayer();engine.Dispose();}
    }
    [STAThread] static int Main(string[] args) {
        var app=new Application();
        var frame=new DispatcherFrame();
        Exception failure=null;
        app.Dispatcher.InvokeAsync(async ()=>{
            try {await new Desktop().CheckAudio(args[0]);}
            catch(Exception ex){failure=ex;}
            finally {frame.Continue=false;}
        });
        Dispatcher.PushFrame(frame);
        if(failure==null)return 0;
        Console.Error.WriteLine(failure);
        return 1;
    }
}
