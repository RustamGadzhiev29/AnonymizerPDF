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
    ComboBox SpeechModel {get{return Get<ComboBox>("SpeechModel");}}
    string SelectedModel {get{return (string)((ComboBoxItem)SpeechModel.SelectedItem).Tag;}}
    static string ModelTitle(string model) {
        return model=="gigaam-v4"?"GigaAM-v4":"Whisper Large-v3 Turbo";
    }
    string draftModel;
    void UpdateModelInfo() {
        Visible("VerifyFast",!textMode && SelectedModel=="gigaam-v4");
        if(textMode) {
            Label("SpeechInfo").Text="Текстовый документ   ·   Обработка на этом ПК";
            return;
        }
        string title=draftModel==null?ModelTitle(SelectedModel):"Текст • "+ModelTitle(draftModel);
        Label("SpeechInfo").Text=title+"   ·   Русский язык   ·   На этом ПК";
    }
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
        return !audioDirty || Confirm(textMode?"Правки или копия ещё не сохранены. Закрыть текст без сохранения?":
            "Расшифровка или правки ещё не сохранены. Закрыть запись без сохранения?");
    }
    void SelectEditor(bool text) {
        if(busy)return;
        if(text!=textMode) {
            if(!DiscardAudio())return;
            ClosePlayer();
            audioPath=textPath=null;
            textMode=text;
            SetDraft("",new AudioAlert[0]);
        }
        SwitchMode(true);
    }
    void SwitchMode(bool value) {
        if(busy)return;
        PauseAudio();
        audioMode=value;
        Visible("AudioView",value);
        Visible("PdfView",!value);
        Visible("Open",!value);
        Visible("OpenAudio",value);
        Btn("AudioMode").Background=value && !textMode?Jade:Brushes.Transparent;
        Btn("TextMode").Background=value && textMode?Jade:Brushes.Transparent;
        Btn("PdfMode").Background=value?Brushes.Transparent:Jade;
        if(value) {
            Btn("OpenAudio").Content=textMode?"Открыть текст":"Открыть аудио";
            Btn("OpenAudio").ToolTip=textMode?"Открыть TXT, DOCX, MD или LOG (Ctrl+O)":"Открыть MP3 или WAV (Ctrl+O)";
            Btn("PickAudio").Content=textMode?"Выбрать файл":"Выбрать запись";
            Btn("DraftTab").Content=textMode?"Исходный текст":"Расшифровка";
            Label("AudioName").Text=EditorOpen?Path.GetFileName(textMode?textPath:audioPath):textMode?"Текст":"Аудиозапись";
            Label("EmptyTitle").Text=textMode?"Обезличивание текста":"Расшифровка записи";
            Label("EmptyFormats").Text=textMode?"Перетащите сюда TXT, DOCX, MD или LOG":"Перетащите сюда MP3 или WAV";
            Label("AudioSettingsHelp").Text=textMode?
                "В копию войдёт только показанный текст. Оформление, изображения, комментарии и колонтитулы Word не переносятся.":
                "Настройки относятся к тексту. Звук в оригинале останется без изменений.";
            Visible("WaveIcon",!textMode);
            Visible("TextIcon",textMode);
            Visible("Recognize",!textMode);
            Visible("PlayLine",!textMode);
            UpdateModelInfo();
        }
        Update();
        if(!value)Status(pages==null?"Перетащите файл в окно или нажмите Ctrl+O.":"Документ открыт. Проверьте маски перед сохранением.");
        else if(textMode)Status(EditorOpen?"Проверьте текст перед экспортом.":"Выберите TXT, DOCX, MD или LOG на этом компьютере.");
        else Status(EditorOpen?"Обработка записи выполняется локально.":"Выберите MP3 или WAV на этом компьютере.");
    }
    bool ExportReady {
        get {return audioMode && !busy && cleanMode && hasCopy && !stale && Tick("AudioChecked") && !String.IsNullOrWhiteSpace(Clean.Text);}
    }
    void UpdateAudio() {
        Btn("PdfMode").IsEnabled=Btn("TextMode").IsEnabled=Btn("AudioMode").IsEnabled=!busy;
        if(!audioMode)return;
        bool open=EditorOpen;
        Btn("PickAudio").IsEnabled=Btn("OpenAudio").IsEnabled=!busy;
        Btn("Recognize").IsEnabled=!textMode && open && !busy;
        Btn("Recognize").Content=Draft.Text.Length>0?"Распознать заново":"Распознать речь";
        Visible("AudioEmpty",!open);
        Visible("Transport",!textMode && open);
        Visible("Draft",open && !cleanMode);
        Visible("Clean",open && cleanMode);
        Visible("HideText",cleanMode);
        Visible("ChecksPanel",!textMode && !cleanMode && Alerts.Children.Count>0);
        Visible("SpeakerPanel",!textMode && !cleanMode);
        Get<StackPanel>("SpeakerPanel").IsEnabled=!busy;
        UpdateCopyPanel();
        Btn("DraftTab").Background=cleanMode?Brushes.White:Pale;
        Btn("CleanTab").Background=cleanMode?Pale:Brushes.White;
        Btn("CleanTab").IsEnabled=hasCopy && !busy;
        Btn("DraftTab").IsEnabled=!busy && open;
        Btn("PlayLine").IsEnabled=!textMode && open && !busy && Draft.Text.Length>0;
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
            "Проверьте имена, даты рождения, адреса и числа, в том числе написанные словами. Выделите пропуск и нажмите «Скрыть выделение»."):
            textMode?(open?"Проверьте исходный текст и выберите категории данных. Сохранить можно только проверенную копию.":
                "Обработка выполняется на этом компьютере. Исходный файл останется без изменений."):
            open?"Исходный текст может содержать персональные данные. Сверьте речь с записью и исправьте ошибки до обезличивания.":
            "Аудио и текст обрабатываются на этом компьютере. Экспортируется только проверенная текстовая копия.";
    }
    void AudioChanged(bool source) {
        if(switching)return;
        if(source && hasCopy)stale=true;
        if(hasCopy)InvalidateCandidates();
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
    void SetDraft(string text,AudioAlert[] issues,string speakerWarning=null) {
        switching=true;
        SetEditor(Draft,text.Replace("\r\n","\n").Replace('\r','\n').Replace("\n","\r\n"));
        draftModel=!textMode && text.Length>0?SelectedModel:null;
        UpdateModelInfo();
        ShowSpeakers(speakerWarning);
        SetEditor(Clean,"");
        Get<CheckBox>("AudioChecked").IsChecked=false;
        cleanMode=stale=hasCopy=false;
        Candidates.Children.Clear();
        audioDirty=!textMode && text.Length>0;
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

    async void PickAudio() {
        if(busy)return;
        if(textMode) {
            var picker=new OpenFileDialog {Filter=TextFilter,Title="Открыть текстовый файл"};
            if(picker.ShowDialog(win)==true)await OpenInput(picker.FileName);
            return;
        }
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
            textMode=false;
            textPath=null;
            audioLock=stream;
            audioPath=path;
            SwitchMode(true);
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

    Task ProcessAudio(bool speech) {return RunAudioJob(speech,false);}
    async Task RunAudioJob(bool speech,bool reviewOnly) {
        if(busy || !EditorOpen || (speech && textMode))return;
        if(reviewOnly && (!audioMode || !ReviewEnabled || String.IsNullOrWhiteSpace(Clean.Text)))return;
        if(speech && !DiscardAudio())return;
        if(!speech && !reviewOnly && hasCopy && audioDirty && !Confirm("Заменить копию для экспорта результатом нового поиска? Правки в копии будут потеряны."))return;
        PauseAudio();
        cancelled=false;
        await Run(speech?"Запуск распознавания…":"Запуск локального поиска…",async ()=>{
            using(var job=new LocalEngine()) {
                audioJob=job;
                job.Progress=Progress;
                try {
                    await job.Start(speech);
                    if(cancelled)return;
                    if(reviewOnly) {
                        bool ok=await CheckCopy(job);
                        if(!cancelled)Status(Label("CopySummary").Text,!ok || Candidates.Children.Count>0);
                        return;
                    }
                    var result=speech ? await job.Ask(new {op="transcribe",path=audioPath,model=SelectedModel,
                        verifyFast=SelectedModel=="gigaam-v4" && Tick("VerifyFast"),
                        diarize=Tick("Diarize"),speakerCount=SpeakerCount.SelectedIndex}) :
                        await job.Ask(new {op="text",text=Draft.Text,types=AudioTypes()});
                    if(cancelled)return;
                    if(speech) {
                        if(result.model!=SelectedModel)throw new InvalidOperationException("Не удалось подтвердить выбранную модель распознавания.");
                        SetDraft(result.text,result.alerts,result.speakerWarning);
                        if(Seek.Maximum==0)Seek.Maximum=result.duration;
                        ShowPosition();
                        if(!String.IsNullOrEmpty(result.speakerWarning))Status(result.speakerWarning,true);
                        else Status(result.text.Length==0?"Речь не распознана. Проверьте звук и паузы.":
                            "Расшифровка готова. Отрывков для проверки: "+result.alerts.Length+". Сверьте текст и нажмите «Обезличить текст».",result.alerts.Length>0);
                    } else {
                        switching=true;
                        SetEditor(Clean,result.text.Replace("\r\n","\n").Replace('\r','\n').Replace("\n","\r\n"));
                        Candidates.Children.Clear();
                        cleanMode=hasCopy=audioDirty=true;
                        stale=switching=false;
                        Get<CheckBox>("AudioChecked").IsChecked=false;
                        bool checkedCopy=true;
                        if(ReviewEnabled) {
                            UpdateAudio();
                            checkedCopy=await CheckCopy(job);
                            if(cancelled)return;
                        }
                        int pending=Candidates.Children.Count;
                        Status((result.count==0?"Масок нет.":"Скрыто слов: "+result.count+".")+
                            (!checkedCopy?" Проверка spaCy не выполнена. Проверьте копию вручную.":
                            pending>0?" Проверьте подсказки spaCy: "+pending+".":" Проверьте текст вручную.")+
                            (result.missed>0?" Часть данных не удалось сопоставить с текстом.":""),
                            !checkedCopy || pending>0 || result.count==0 || result.missed>0);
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
        var dlg=new SaveFileDialog {Filter="Текст UTF-8|*.txt|Документ Word|*.docx",FileName=textMode?"Обезличенный текст":"Обезличенная расшифровка",
            Title="Сохранить проверенную копию",AddExtension=true};
        if(textMode) {
            dlg.InitialDirectory=Path.GetDirectoryName(textPath);
            if(MatchesFormat(textPath,"*.docx"))dlg.FilterIndex=2;
        }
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
        Status("Сохранена проверенная текстовая копия. Оригинал не изменён.");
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
        SpeechModel.SelectionChanged+=(s,e)=>UpdateModelInfo();
        UpdateModelInfo();
        WireSpeakers();
        Btn("AudioMode").Click+=(s,e)=>SelectEditor(false);
        Btn("TextMode").Click+=(s,e)=>SelectEditor(true);
        Btn("PdfMode").Click+=(s,e)=>SwitchMode(false);
        Btn("OpenAudio").Click+=(s,e)=>PickAudio();
        Btn("PickAudio").Click+=(s,e)=>PickAudio();
        Btn("Recognize").Click+=async (s,e)=>await ProcessAudio(true);
        Btn("MaskAudio").Click+=async (s,e)=>await ProcessAudio(false);
        Btn("RescanCopy").Click+=async (s,e)=>await RunAudioJob(false,true);
        Btn("AudioSave").Click+=(s,e)=>SaveAudioDialog();
        Btn("DraftTab").Click+=(s,e)=>{cleanMode=false;UpdateAudio();};
        Btn("CleanTab").Click+=(s,e)=>{cleanMode=true;UpdateAudio();};
        Btn("HideText").Click+=(s,e)=>HideSelection();
        Draft.TextChanged+=(s,e)=>AudioChanged(true);
        Clean.TextChanged+=(s,e)=>AudioChanged(false);
        Clean.SelectionChanged+=(s,e)=>Btn("HideText").IsEnabled=!busy && Clean.SelectionLength>0;
        Get<CheckBox>("AudioChecked").Checked+=(s,e)=>UpdateAudio();
        Get<CheckBox>("AudioChecked").Unchecked+=(s,e)=>UpdateAudio();
        foreach(var source in Get<StackPanel>("Types").Children.OfType<CheckBox>()) {
            var option=new CheckBox {Content=source.Content,Tag=source.Tag,ToolTip=source.ToolTip,IsChecked=true,FontSize=13};
            Get<StackPanel>("AudioTypes").Children.Add(option);
        }
        foreach(var option in Get<StackPanel>("AudioTypes").Children.OfType<CheckBox>())
            option.Click+=(s,e)=>{if(hasCopy)AudioChanged(true);else UpdateAudio();};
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
