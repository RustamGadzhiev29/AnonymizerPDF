using System;
using System.IO;
using System.IO.Packaging;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using System.Xml;
using Microsoft.Win32;

partial class Desktop {
    bool audioMode, cleanMode, hasCopy, audioDirty, stale, switching, cancelled, playing, sliding;
    string audioPath;
    FileStream audioLock;
    LocalEngine audioJob;
    MediaPlayer player;
    readonly DispatcherTimer ticker=new DispatcherTimer {Interval=TimeSpan.FromMilliseconds(250)};
    TextBox Draft {get{return Get<TextBox>("Draft");}}
    TextBox Clean {get{return Get<TextBox>("Clean");}}
    Slider Seek {get{return Get<Slider>("Seek");}}
    StackPanel Alerts {get{return Get<StackPanel>("AudioAlerts");}}
    string[] AudioTypes() {
        return Get<StackPanel>("AudioTypes").Children.OfType<CheckBox>()
            .Where(c=>c.IsChecked==true).SelectMany(c=>c.Tag.ToString().Split(',')).ToArray();
    }
    static string Clock(double value) {
        var t=TimeSpan.FromSeconds(Math.Max(0,value));
        return ((int)t.TotalHours).ToString("00")+":"+t.Minutes.ToString("00")+":"+t.Seconds.ToString("00");
    }
    static bool IsAudio(string path) {
        string ext=Path.GetExtension(path).ToLowerInvariant();
        return ext==".mp3" || ext==".wav";
    }
    static string LocalPath(string path) {
        const string error="Выберите файл на локальном диске без сетевых путей и ссылок.";
        if(String.IsNullOrEmpty(path) || path.StartsWith(@"\\") || path.StartsWith("//"))throw new IOException(error);
        path=Path.GetFullPath(path);
        if(path.Length<3 || path[1]!=':' || path.IndexOf(':',2)>=0)throw new IOException(error);
        var type=new DriveInfo(Path.GetPathRoot(path)).DriveType;
        if(type!=DriveType.Fixed && type!=DriveType.Removable && type!=DriveType.Ram)throw new IOException(error);
        for(var parent=Directory.GetParent(path);parent!=null;parent=parent.Parent)
            if((parent.Attributes & FileAttributes.ReparsePoint)!=0)throw new IOException(error);
        if(File.Exists(path) && (File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)throw new IOException(error);
        return path;
    }
    bool DiscardAudio() {
        return !audioDirty || Confirm("Расшифровка или правки ещё не сохранены. Закрыть запись без сохранения?");
    }
    void SwitchMode(bool value) {
        if(busy)return;
        PauseAudio();
        audioMode=value;
        Visible("AudioView",value);
        Visible("PdfView",!value);
        Visible("Open",!value);
        Visible("OpenAudio",value);
        Btn("AudioMode").Background=value?Jade:Brushes.Transparent;
        Btn("PdfMode").Background=value?Brushes.Transparent:Jade;
        Update();
        Status(value?(audioPath==null?"Выберите MP3 или WAV на этом компьютере.":"Обработка записи выполняется локально."):
            (pages==null?"Откройте PDF или перетащите его в окно.":"Документ открыт. Проверьте маски перед сохранением."));
    }
    bool ExportReady {
        get {return audioMode && !busy && cleanMode && hasCopy && !stale && Tick("AudioChecked") && !String.IsNullOrWhiteSpace(Clean.Text);}
    }
    void UpdateAudio() {
        Btn("PdfMode").IsEnabled=Btn("AudioMode").IsEnabled=!busy;
        if(!audioMode)return;
        bool open=audioPath!=null;
        Btn("PickAudio").IsEnabled=Btn("OpenAudio").IsEnabled=!busy;
        Btn("Recognize").IsEnabled=open && !busy;
        Btn("Recognize").Content=Draft.Text.Length>0?"Распознать заново":"Распознать речь";
        Visible("AudioEmpty",!open);
        Visible("Transport",open);
        Visible("Draft",open && !cleanMode);
        Visible("Clean",open && cleanMode);
        Visible("HideText",cleanMode);
        Visible("ChecksPanel",!cleanMode && Alerts.Children.Count>0);
        Btn("DraftTab").Background=cleanMode?Brushes.White:Pale;
        Btn("CleanTab").Background=cleanMode?Pale:Brushes.White;
        Btn("CleanTab").IsEnabled=hasCopy && !busy;
        Btn("DraftTab").IsEnabled=!busy && open;
        Btn("PlayLine").IsEnabled=open && !busy && Draft.Text.Length>0;
        Btn("MaskAudio").IsEnabled=!busy && !String.IsNullOrWhiteSpace(Draft.Text) && AudioTypes().Length>0;
        Get<StackPanel>("AudioTypes").IsEnabled=!busy;
        Get<Expander>("AudioOptions").Header="Категории данных  ·  "+Get<StackPanel>("AudioTypes").Children.OfType<CheckBox>().Count(c=>c.IsChecked==true);
        Get<StackPanel>("ChecksPanel").IsEnabled=!busy;
        Draft.IsReadOnly=Clean.IsReadOnly=busy;
        Get<CheckBox>("AudioChecked").IsEnabled=!busy && cleanMode && !stale && hasCopy;
        Btn("HideText").IsEnabled=!busy && Clean.SelectionLength>0;
        Btn("MaskAudio").Content=hasCopy?"Повторить обезличивание":"Обезличить текст";
        Btn("AudioSave").IsEnabled=ExportReady;
        Label("AudioHint").Text=cleanMode?(stale?"Исходник или настройки изменились. Повторите обезличивание перед экспортом.":
            "Проверьте имена, адреса и числа, в том числе написанные словами. Выделите пропуск и нажмите «Скрыть выделение»."):
            open?"Исходный текст может содержать персональные данные. Сверьте речь с записью и исправьте ошибки до обезличивания.":
            "Аудио и текст обрабатываются на этом компьютере. Экспортируется только проверенная текстовая копия.";
    }
    void AudioChanged(bool source) {
        if(switching)return;
        if(source && hasCopy)stale=true;
        audioDirty=true;
        Get<CheckBox>("AudioChecked").IsChecked=false;
        UpdateAudio();
    }
    void SetEditor(TextBox box,string text) {
        box.IsUndoEnabled=false;
        box.Text=text;
        box.CaretIndex=0;
        box.ScrollToHome();
        box.IsUndoEnabled=true;
    }
    void SetDraft(string text,AudioAlert[] issues) {
        switching=true;
        SetEditor(Draft,text);
        SetEditor(Clean,"");
        Get<CheckBox>("AudioChecked").IsChecked=false;
        cleanMode=stale=hasCopy=false;
        audioDirty=text.Length>0;
        Alerts.Children.Clear();
        Get<Expander>("AudioOptions").IsExpanded=issues.Length==0;
        foreach(var alert in issues) {
            var link=new Button {Content="▶   "+Clock(alert.start)+"   "+alert.label,Margin=new Thickness(0,3,0,3),
                Style=(Style)win.Resources["Tool"],Foreground=Amber,ToolTip="До "+Clock(alert.end)};
            link.Click+=(s,e)=>{
                var mark=Regex.Matches(Draft.Text,@"(?m)^\[(\d{2,3}):(\d\d):(\d\d)\]").Cast<Match>()
                    .LastOrDefault(m=>Seconds(m)<=alert.start);
                Draft.Focus();
                Draft.CaretIndex=mark==null?0:mark.Index;
                int line=Draft.GetLineIndexFromCharacterIndex(Draft.CaretIndex);
                if(line>=0)Draft.ScrollToLine(line);
                SeekTo(Math.Max(0,alert.start-1));
                PlayAudio();
            };
            Alerts.Children.Add(link);
            if(!String.IsNullOrWhiteSpace(alert.suggestion))
                Alerts.Children.Add(new TextBox {Text=alert.suggestion,TextWrapping=TextWrapping.Wrap,IsReadOnly=true,
                    Background=Brushes.FloralWhite,BorderThickness=new Thickness(0),Padding=new Thickness(8),
                    MaxHeight=130,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,FontSize=13});
        }
        Label("AlertCount").Text="Сверить со звуком  ·  "+issues.Length;
        switching=false;
        UpdateAudio();
    }

    void PickAudio() {
        if(busy)return;
        var dlg=new OpenFileDialog {Filter="Аудиозаписи|*.mp3;*.wav",Title="Открыть запись с компьютера"};
        if(dlg.ShowDialog(win)==true)OpenAudio(dlg.FileName);
    }
    void OpenAudio(string path) {
        if(busy || !DiscardAudio())return;
        try {
            path=LocalPath(path);
            if(!IsAudio(path))throw new IOException("Выберите MP3 или WAV.");
            var stream=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read);
            try {
                var header=new byte[12];
                int size=stream.Read(header,0,header.Length);
                bool wav=Encoding.ASCII.GetString(header,0,4)=="RIFF" && Encoding.ASCII.GetString(header,8,4)=="WAVE";
                bool mp3=Encoding.ASCII.GetString(header,0,3)=="ID3" || (header[0]==255 && (header[1]&224)==224);
                if(size<12 || !(path.EndsWith(".wav",StringComparison.OrdinalIgnoreCase)?wav:mp3))
                    throw new IOException("Не удалось прочитать заголовок MP3 или WAV.");
            } catch {stream.Dispose();throw;}
            ClosePlayer();
            audioLock=stream;
            audioPath=path;
            SwitchMode(true);
            Label("AudioName").Text=Path.GetFileName(path);
            SetDraft("",new AudioAlert[0]);
            Seek.Maximum=0;
            Seek.Value=0;
            ShowPosition();
            player=new MediaPlayer();
            player.MediaOpened+=(s,e)=>{
                if(s!=player || !player.NaturalDuration.HasTimeSpan)return;
                Seek.Maximum=player.NaturalDuration.TimeSpan.TotalSeconds;
                ShowPosition();
            };
            player.MediaEnded+=(s,e)=>{if(s==player){PauseAudio(); SeekTo(0);}};
            player.MediaFailed+=(s,e)=>{if(s==player){PauseAudio();Status("Windows не воспроизводит этот файл. Распознавание можно запустить отдельно.",true);}};
            player.Open(new Uri(path,UriKind.Absolute));
            Status("Нажмите «Распознать речь». Оригинал не изменится.");
        } catch(Exception ex){Status(ex.Message,true);}
    }
    void ClosePlayer() {
        PauseAudio();
        if(player!=null){player.Close();player=null;}
        if(audioLock!=null){audioLock.Dispose();audioLock=null;}
    }
    void ShowPosition() {
        Label("AudioTime").Text=Clock(Seek.Value)+" / "+Clock(Seek.Maximum);
    }
    void PauseAudio() {
        ticker.Stop();
        if(playing && player!=null)player.Pause();
        playing=false;
        Btn("Play").Content="▶";
    }
    void PlayAudio() {
        if(player==null)return;
        player.Play();
        playing=true;
        ticker.Start();
        Btn("Play").Content="Ⅱ";
    }
    void SeekTo(double sec) {
        Seek.Value=Math.Min(Seek.Maximum,sec);
        if(player!=null)player.Position=TimeSpan.FromSeconds(Seek.Value);
        ShowPosition();
    }
    static int Seconds(Match m) {
        return int.Parse(m.Groups[1].Value)*3600+int.Parse(m.Groups[2].Value)*60+int.Parse(m.Groups[3].Value);
    }
    void PlayLine() {
        TextBox box=cleanMode?Clean:Draft;
        var matches=Regex.Matches(box.Text,@"(?m)^\[(\d{2,3}):(\d\d):(\d\d)\]");
        var m=matches.Cast<Match>().LastOrDefault(x=>x.Index<=box.CaretIndex);
        if(m==null){Status("Перед курсором нет таймкода.",true);return;}
        SeekTo(Seconds(m));
        PlayAudio();
    }

    async Task ProcessAudio(bool speech) {
        if(busy || audioPath==null)return;
        if(speech && !DiscardAudio())return;
        if(!speech && hasCopy && audioDirty && !Confirm("Заменить копию для экспорта результатом нового поиска? Правки в копии будут потеряны."))return;
        PauseAudio();
        cancelled=false;
        await Run(speech?"Запуск Whisper…":"Запуск локального поиска…",async ()=>{
            using(var job=new LocalEngine()) {
                audioJob=job;
                job.Progress=Progress;
                try {
                    await job.Start(speech);
                    if(cancelled)return;
                    var result=speech ? await job.Ask(new {op="transcribe",path=audioPath}) :
                        await job.Ask(new {op="text",text=Draft.Text,types=AudioTypes()});
                    if(cancelled)return;
                    if(speech) {
                        SetDraft(result.text,result.alerts);
                        if(Seek.Maximum==0)Seek.Maximum=result.duration;
                        ShowPosition();
                        Status(result.text.Length==0?"Речь не распознана. Проверьте звук и паузы.":
                            "Расшифровка готова. Отрывков для проверки: "+result.alerts.Length+". Сверьте текст и нажмите «Обезличить текст».",result.alerts.Length>0);
                    } else {
                        switching=true;
                        SetEditor(Clean,result.text);
                        cleanMode=hasCopy=audioDirty=true;
                        stale=switching=false;
                        Get<CheckBox>("AudioChecked").IsChecked=false;
                        Status((result.count==0?"Масок нет. Проверьте текст вручную.":"Скрыто слов: "+result.count+". Проверьте результат.")+
                            (result.missed>0?" Часть данных не удалось сопоставить с текстом.":""),
                            result.count==0 || result.missed>0);
                    }
                } catch {
                    if(!cancelled)throw;
                } finally {
                    audioJob=null;
                    if(cancelled)Status("Обработка остановлена. Прежний текст сохранён в окне.");
                }
            }
        },true);
    }
    void CancelAudio() {
        if(audioJob==null)return;
        cancelled=true;
        try {audioJob.Stop();}
        catch(Exception){Status("Не удалось остановить обработчик. Дождитесь завершения.",true);}
    }
    void SaveAudioDialog() {
        if(!ExportReady)return;
        var dlg=new SaveFileDialog {Filter="Текст UTF-8|*.txt|Документ Word|*.docx",FileName="Обезличенная расшифровка",
            Title="Сохранить проверенную копию",AddExtension=true};
        if(dlg.ShowDialog(win)!=true)return;
        try {SaveAudio(dlg.FileName);}
        catch(Exception ex){Status(ex.Message,true);}
    }
    void SaveAudio(string path) {
        if(!ExportReady)throw new InvalidOperationException("Сначала проверьте копию для экспорта.");
        path=LocalPath(path);
        var ext=Path.GetExtension(path).ToLowerInvariant();
        if(ext!=".txt" && ext!=".docx")throw new IOException("Выберите TXT или DOCX.");
        if(File.Exists(path))throw new IOException("Файл уже существует. Выберите новое имя для копии.");
        var tmp=Path.Combine(Path.GetDirectoryName(path),Guid.NewGuid().ToString("N")+".tmp");
        using(var buffer=new MemoryStream()) {
            if(ext==".docx")WriteWord(buffer,Clean.Text);
            else {
                var b=new UTF8Encoding(false).GetBytes(Clean.Text);
                buffer.Write(b,0,b.Length);
            }
            using(var output=new FileStream(tmp,FileMode.CreateNew,FileAccess.Write,FileShare.None)) {
                try {buffer.WriteTo(output);}
                catch {output.Dispose();File.Delete(tmp);throw;}
            }
            try {File.Move(tmp,path);}
            finally {if(File.Exists(tmp))File.Delete(tmp);}
        }
        audioDirty=false;
        Status("Сохранена проверенная текстовая копия. Аудиозапись не изменена.");
    }
    static void WriteWord(Stream stream,string text) {
        const string ns="http://schemas.openxmlformats.org/wordprocessingml/2006/main";
        using(var package=Package.Open(stream,FileMode.Create,FileAccess.ReadWrite)) {
            var uri=new Uri("/word/document.xml",UriKind.Relative);
            var part=package.CreatePart(uri,"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",CompressionOption.Normal);
            package.CreateRelationship(uri,TargetMode.Internal,"http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument");
            using(var content=part.GetStream())
            using(var xml=XmlWriter.Create(content,new XmlWriterSettings{Encoding=new UTF8Encoding(false)})) {
                xml.WriteStartElement("w","document",ns);
                xml.WriteStartElement("w","body",ns);
                foreach(var line in text.Replace("\r\n","\n").Replace('\r','\n').Split('\n')) {
                    xml.WriteStartElement("w","p",ns);
                    xml.WriteStartElement("w","r",ns);
                    xml.WriteStartElement("w","t",ns);
                    xml.WriteAttributeString("xml","space",null,"preserve");
                    xml.WriteString(line);
                    xml.WriteEndElement();
                    xml.WriteEndElement();
                    xml.WriteEndElement();
                }
                xml.WriteEndElement();
                xml.WriteEndElement();
            }
        }
    }

    void WireAudio() {
        Btn("AudioMode").Click+=(s,e)=>SwitchMode(true);
        Btn("PdfMode").Click+=(s,e)=>SwitchMode(false);
        Btn("OpenAudio").Click+=(s,e)=>PickAudio();
        Btn("PickAudio").Click+=(s,e)=>PickAudio();
        Btn("Recognize").Click+=async (s,e)=>await ProcessAudio(true);
        Btn("MaskAudio").Click+=async (s,e)=>await ProcessAudio(false);
        Btn("AudioSave").Click+=(s,e)=>SaveAudioDialog();
        Btn("DraftTab").Click+=(s,e)=>{cleanMode=false;UpdateAudio();};
        Btn("CleanTab").Click+=(s,e)=>{cleanMode=true;UpdateAudio();};
        Btn("HideText").Click+=(s,e)=>{if(Clean.SelectionLength>0)Clean.SelectedText="[СКРЫТО]";};
        Draft.TextChanged+=(s,e)=>AudioChanged(true);
        Clean.TextChanged+=(s,e)=>AudioChanged(false);
        Clean.SelectionChanged+=(s,e)=>Btn("HideText").IsEnabled=!busy && Clean.SelectionLength>0;
        Get<CheckBox>("AudioChecked").Checked+=(s,e)=>UpdateAudio();
        Get<CheckBox>("AudioChecked").Unchecked+=(s,e)=>UpdateAudio();
        foreach(var source in Get<StackPanel>("Types").Children.OfType<CheckBox>()) {
            var option=new CheckBox {Content=source.Content,Tag=source.Tag,ToolTip=source.ToolTip,IsChecked=true,FontSize=13};
            option.Click+=(s,e)=>{if(hasCopy)AudioChanged(true);else UpdateAudio();};
            Get<StackPanel>("AudioTypes").Children.Add(option);
        }
        Btn("Play").Click+=(s,e)=>{if(playing)PauseAudio();else PlayAudio();};
        Btn("PlayLine").Click+=(s,e)=>PlayLine();
        Seek.ValueChanged+=(s,e)=>{
            if(!sliding && player!=null)player.Position=TimeSpan.FromSeconds(Seek.Value);
            ShowPosition();
        };
        ticker.Tick+=(s,e)=>{
            if(player==null || Seek.IsMouseCaptureWithin)return;
            sliding=true;
            Seek.Value=player.Position.TotalSeconds;
            sliding=false;
        };
        win.Closed+=(s,e)=>ClosePlayer();
        SwitchMode(false);
    }
}
