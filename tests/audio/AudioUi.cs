using System;
using System.IO;
using System.Linq;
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
    static void ClickCard(Border card,string action) {
        ((Button)card.FindName(action)).RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
    }
    void TestSpeakerRoles() {
        Check(Tick("Diarize") && SpeakerCount.SelectedIndex==0,"auto speaker mode");
        Get<CheckBox>("Diarize").IsChecked=false;
        Check(!SpeakerCount.IsEnabled,"speaker count disabled");
        Get<CheckBox>("Diarize").IsChecked=true;
        var text="[00:00:01] [Участник 1] Вы согласны?\r\n"+
                 "[00:00:03] [Участник 2] Согласен.\r\n"+
                 "[00:00:04] [Участник 1] Спасибо.\r\n"+
                 "[00:00:05] [Говорят одновременно] Вопросы?\r\n"+
                 "[00:00:06] [Участник ?] Нет.";
        SetDraft(text,new AudioAlert[0]);
        Get<Expander>("SpeakerRoles").IsExpanded=true;
        Check(SpeakerRows.Children.Count==2,"participant list");
        var first=(DockPanel)SpeakerRows.Children[0];
        var button=(Button)first.Children[0];
        var role=(ComboBox)first.Children[1];
        button.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        Check(playing && Draft.SelectedText.Contains("00:00:01"),"first speaker turn");
        button.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        Check(playing && Draft.SelectedText.Contains("00:00:04"),"next speaker turn");
        PauseAudio();
        role.SelectedItem="Судья";
        Check(Draft.Text==text.Replace("[Участник 1]","[Участник 1 · Судья]"),"role per speaker");
        ((ComboBox)((DockPanel)SpeakerRows.Children[1]).Children[1]).SelectedItem="Представитель";
        Get<Expander>("AudioOptions").IsExpanded=false;
        RenderUi("speakers",1120,714);
        RenderUi("speakers-small",913,565);
        role.SelectedIndex=0;
        Check(!Draft.Text.Contains("Судья") && Draft.Text.Contains("Представитель"),"role correction");
        SetDraft("[00:00:01] Без меток.",new AudioAlert[0],"Нет модели.");
        Check(SpeakerRows.Children.Count==0 && Label("SpeakerNote").Text=="Нет модели.","no role carry-over");
        Console.WriteLine("Speaker controls OK");
    }
    async Task TestCopyReview() {
        string original=Draft.Text;
        string sample="[00:00:01] Истец Иванов Иван Иванович.\r\n"+
                      "[00:00:04] Петров Пётр живёт в Москве. Его видели в Казани.";
        Clean.Text=sample;
        Check(!ExportReady && Candidates.Children.Count==0 && Btn("RescanCopy").IsEnabled,"edited copy");
        await RunAudioJob(false,true);
        Check(Clean.Text==sample && Draft.Text==original && Candidates.Children.Count==4,"local spaCy review");
        RenderUi("review",1160,740);
        var first=(Border)Candidates.Children[0];
        var later=(Border)Candidates.Children[2];
        ClickCard(later,"Jump");
        Check(playing && Clean.SelectedText=="Москве" && Math.Abs(Seek.Value-4)<0.5,"review navigation");
        ClickCard(first,"Hide");
        Check(!playing && Clean.Text==sample.Replace("Иванов Иван Иванович",MaskLabel)
              && !ExportReady && Candidates.Children.Count==3,"review hide");
        ClickCard(later,"Jump");
        Check(Clean.SelectedText=="Москве","offset after earlier edit");
        var before=Clean.Text;
        ClickCard(later,"Dismiss");
        Check(Clean.Text==before && Candidates.Children.Count==2 && !playing,"dismiss unchanged");
        RenderUi("review-small",913,565);
        ClickCard((Border)Candidates.Children[0],"Jump");
        Btn("HideText").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        Check(Candidates.Children.Count==1 && !Clean.Text.Contains("Петров Пётр"),"hide from selection");
        before=Clean.Text;
        Clean.AppendText(" ");
        Check(Candidates.Children.Count==0 && !ExportReady,"manual edit invalidates old suggestions");
        ClickCard(first,"Hide");
        Check(Clean.Text==before+" ","detached button");
        Clean.Text="[00:00:02] Петров и Петров.";
        SetCandidates(new[]{new CopyCandidate{tag="PER",offset=11,length=6},
                            new CopyCandidate{tag="PER",offset=20,length=6}});
        ClickCard((Border)Candidates.Children[1],"Hide");
        Check(Clean.Text=="[00:00:02] Петров и [СКРЫТО].","only selected occurrence");
        ClickCard((Border)Candidates.Children[0],"Dismiss");
        Check(Candidates.Children.Count==0 && Clean.Text.Contains("Петров") && Draft.Text==original,"resolved");
        Clean.Undo();
        Check(Clean.Text=="[00:00:02] Петров и Петров." && !ExportReady,"undo reviewed mask");
        Clean.Text="🎙 Петров";
        SetCandidates(new[]{new CopyCandidate{tag="PER",offset=3,length=6}});
        ClickCard((Border)Candidates.Children[0],"Jump");
        Check(!playing && Clean.SelectedText=="Петров","no timestamp and UTF-16 selection");
        using(var stopped=new LocalEngine()) {
            Check(!await CheckCopy(stopped) && Clean.Text=="🎙 Петров" && Candidates.Children.Count==0
                && Label("CopySummary").Text.Contains("не выполнена"),"optional worker fallback");
        }
        Console.WriteLine("Copy review OK");
    }
    async Task CheckAudio(string input) {
        try {
            SwitchMode(true);
            Check(SelectedModel=="large-v3-turbo" && !Tick("VerifyFast") &&
                  Get<CheckBox>("VerifyFast").Visibility==Visibility.Collapsed,"Whisper default");
            var birth=Get<StackPanel>("AudioTypes").Children.OfType<CheckBox>()
                .Single(option=>(string)option.Tag=="BIRTH_DATE");
            Check(AudioTypes().Contains("BIRTH_DATE") && !Get<StackPanel>("Types").Children.OfType<CheckBox>()
                .Any(option=>(string)option.Tag=="BIRTH_DATE"),"audio birth date category");
            RenderUi("empty",1150,715);
            Check(!Btn("AudioSave").IsEnabled && !Btn("Recognize").IsEnabled,"empty");
            await OpenInput(input);
            Check(audioMode && audioLock!=null && Btn("Recognize").IsEnabled,"open");
            SpeechModel.SelectedIndex=1;
            Check(SelectedModel=="gigaam-v4" && Label("SpeechInfo").Text.Contains("GigaAM-v4") &&
                  Get<CheckBox>("VerifyFast").Visibility==Visibility.Visible,"fast option");
            RenderUi("fast",913,565);
            var first=ProcessAudio(true);
            Check(!SpeechModel.IsEnabled,"no switching during processing");
            await Task.Delay(500);
            CancelAudio();
            await first;
            Check(!busy && !hasCopy && Draft.Text.Length==0 && cancelled,"cancel");
            Console.WriteLine("Cancel OK");
            SpeechModel.SelectedIndex=0;
            await ProcessAudio(true);
            Check(Draft.Text.StartsWith("[00:") && Draft.Text.Length>30,"ASR");
            string received=Draft.Text;
            SpeechModel.SelectedIndex=1;
            Check(Draft.Text==received && draftModel=="large-v3-turbo" &&
                  Label("SpeechInfo").Text.Contains("Whisper"),"selection does not relabel an existing draft");
            SpeechModel.SelectedIndex=0;
            Check(Seek.Maximum>0,"duration");
            Console.WriteLine("Transcript characters: "+Draft.Text.Length);
            player.IsMuted=true;
            PlayLine();
            await Task.Delay(1000);
            Check(player.Position.TotalSeconds>0,"local playback");
            PauseAudio();
            SetDraft(Draft.Text,new[]{new AudioAlert {start=5,end=7,label="Возможный пропуск",suggestion="Вариант для проверки"}});
            RenderUi("transcript",1100,705);
            ((Button)Alerts.Children[0]).RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            Check(playing && Draft.CaretIndex>0,"alert navigation");
            PauseAudio();
            TestSpeakerRoles();
            Draft.Text="[00:00:01] [Участник 2 · Истец] Истец Иванов Иван Иванович. Паспорт 45 12 № 345678.\r\n"+
                       "[00:00:09] Документ <проверен> & принят.\r\n"+
                       "[00:00:12] [Участник 1 · Судья] Дата и место рождения?\r\n[00:00:15] [Участник 2 · Истец] 15 мая 1987 года.\r\n"+
                       "[00:00:18] Заседание 21.09.2026. Адрес: улица Лесная, дом 27, корпус 4, квартира 82.";
            await ProcessAudio(false);
            Check(ReviewEnabled && Label("CopySummary").Text=="У spaCy нет подсказок","automatic spaCy check");
            Check(Clean.Text.Contains("[Участник 1 · Судья]") && Clean.Text.Contains("[Участник 2 · Истец]"),"role metadata");
            Check(cleanMode && !Clean.Text.Contains("Иванов") && !Clean.Text.Contains("345678")
                  && Clean.Text.Contains("[СКРЫТО]") && Clean.Text.Contains("[00:00:09]"),"mask");
            Check(Draft.Text.Contains("Иванов") && !Clean.CanUndo,"separate source");
            Check(Clean.Text.Contains("[00:00:15] [Участник 2 · Истец] [СКРЫТО]") && !Clean.Text.Contains("1987")
                  && Clean.Text.Contains("21.09.2026") && !Clean.Text.Contains("27")
                  && !Clean.Text.Contains(" 4,") && !Clean.Text.Contains("82"),"dates and address");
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
            await TestCopyReview();
            SwitchMode(false);
            Check(!ExportReady && !Btn("Save").IsEnabled,"PDF isolation");
            SwitchMode(true);
            Btn("DraftTab").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            Draft.AppendText(" ");
            Btn("CleanTab").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            Check(stale && !ExportReady && !Get<CheckBox>("AudioChecked").IsEnabled,"stale");
            SetDraft("[00:00:01] Родился 25.02.1982. Номер паспорта 42 12 № 876543.",new AudioAlert[0]);
            foreach(var option in Get<StackPanel>("AudioTypes").Children.OfType<CheckBox>())
                option.IsChecked=option==birth;
            await ProcessAudio(false);
            Check(!stale && !ReviewEnabled && Candidates.Children.Count==0
                  && Clean.Text=="[00:00:01] Родился [СКРЫТО]. Номер паспорта 42 12 № 876543.",
                  "birth category only");
            Get<CheckBox>("AudioChecked").IsChecked=true;
            Check(ExportReady,"reviewed after new search");
            birth.IsChecked=false;
            birth.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            Check(!AudioTypes().Contains("BIRTH_DATE") && stale && !ExportReady,"changed birth category");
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
