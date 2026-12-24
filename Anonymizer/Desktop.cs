using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Microsoft.Win32;
using Box = System.Windows.Shapes.Rectangle;
using System.Reflection;

[assembly: AssemblyTitle("Анонимайзер PDF")]
[assembly: AssemblyVersion("0.3.0.0")]
[assembly: AssemblyFileVersion("0.3.0.0")]
[assembly: AssemblyInformationalVersion("0.3.0-beta")]
[assembly: AssemblyProduct("Анонимайзер PDF")]

partial class Desktop {
    readonly LocalEngine engine = new LocalEngine();
    readonly Window win;
    T Get<T>(string key) where T:class {return (T)win.FindName(key);}
    Button Btn(string key) {return Get<Button>(key);}
    TextBlock Label(string key) {return Get<TextBlock>(key);}
    bool Tick(string key) {return Get<CheckBox>(key).IsChecked==true;}
    void Visible(string name,bool yes) {Get<UIElement>(name).Visibility=yes?Visibility.Visible:Visibility.Collapsed;}
    void Status(string value,bool warning=false) {
        Label("Status").Text=value;
        Label("Status").Foreground=warning?Brushes.SaddleBrown:new SolidColorBrush(Color.FromRgb(42,82,94));
    }
    Canvas overlay;
    Grid paper;
    ScrollViewer view;
    TextBox pageNo;
    string file;
    const string Pictures="*.jpg;*.jpeg;*.jfif;*.png;*.bmp;*.webp;*.tif;*.tiff;*.gif";
    const string TextFiles="*.txt;*.md;*.log;*.docx";
    const string TextFilter="Текст и Word|"+TextFiles;
    const string FileFilter="Все поддерживаемые файлы|*.pdf;"+Pictures+";"+TextFiles+";*.mp3;*.wav"+
        "|PDF и изображения|*.pdf;"+Pictures+"|Изображения|"+Pictures+"|"+TextFilter+"|Аудиозаписи|*.mp3;*.wav";
    static bool MatchesFormat(string path,string formats) {
        return formats.Split(';').Contains("*"+Path.GetExtension(path),StringComparer.OrdinalIgnoreCase);
    }
    bool Picture {get{return file!=null && MatchesFormat(file,Pictures);}}
    int index;
    double zoom=1;
    bool busy,dirty,original,analyzed;
    PageInfo[] pages;
    bool[] locked;
    string profile;
    BitmapImage bitmap;
    PageInfo Current {get{return pages[index];}}
    int Total {get{return pages==null?0:pages.Sum(p=>p.boxes.Count);}}

    Point? start;
    Box temp;
    static string Size(long n) {
        return n<1000000?(n/1000.0).ToString("0.0")+" КБ":(n/1000000.0).ToString("0.00")+" МБ";
    }
    string[] Types() {
        return Get<StackPanel>("Types").Children.OfType<CheckBox>().Where(v=>v.IsChecked==true)
            .SelectMany(v=>v.Tag.ToString().Split(',')).ToArray();
    }
    bool Confirm(string message) {
        return MessageBox.Show(win,message,"Анонимайзер PDF",MessageBoxButton.YesNo,MessageBoxImage.Question,MessageBoxResult.No)==MessageBoxResult.Yes;
    }
    bool Discard() {
        return !dirty || Confirm("Есть несохранённые маски. Продолжить без сохранения?");
    }
    string Mode() { return String.Join(",",Types())+Tick("Auto"); }
    void Update() {
        UpdateAudio();
        bool active=pages!=null && !busy;
        bool ready=active && bitmap!=null;
        Btn("Open").IsEnabled=Btn("Choose").IsEnabled=!busy;
        Btn("Scan").IsEnabled=active && Types().Length>0;
        Btn("Scan").Content=analyzed?"Повторить поиск":"Найти данные";
        Get<StackPanel>("Settings").IsEnabled=!busy;
        Get<DockPanel>("Tools").IsEnabled=ready;
        Get<StackPanel>("Nav").IsEnabled=active;
        overlay.IsHitTestVisible=ready && !original;
        Btn("Undo").IsEnabled=ready && !original && State.CanUndo;
        Btn("Remove").IsEnabled=ready && !original && selected!=null;
        Btn("ReviewTab").IsEnabled=active;
        Matches.IsEnabled=active;
        Get<StackPanel>("PageStack").IsEnabled=active;
        Btn("Reviewed").IsEnabled=ready && !original;
        Visible("Save",!audioMode && pages!=null);
        Visible("Tabs",pages!=null);
        Visible("SettingsTitle",pages==null);
        Btn("Reveal").Content=original?"К маскам":"Оригинал";
        Btn("Save").IsEnabled=ready && Total>0 && !original;
        Visible("Cap",!Picture);
        Label("CapHelp").Text=Picture?"Поиск работает по тексту. Лица, подписи и QR-коды закройте вручную.":
            Tick("Cap")?"При сжатии разрешение копии может снизиться до 150 dpi.":"Копия в 300 dpi может оказаться больше оригинала.";
        if(pages==null)return;
        Btn("Reviewed").Content=State.Reviewed?"✓  Проверена":"Отметить";
        Btn("Reviewed").Background=State.Reviewed?Pale:Brushes.White;
        Btn("Reviewed").ToolTip=State.Reviewed?"Снять отметку проверки":"Отметить страницу проверенной";
        Label("PagesTitle").Text="Страницы  "+pages.Length;
        Label("ProgressText").Text="Проверено   "+review.Count(p=>p.Reviewed)+" из "+pages.Length;
        Get<ProgressBar>("ReviewProgress").Value=100.0*review.Count(p=>p.Reviewed)/pages.Length;
        int warnings=Warnings;
        Visible("WarningNext",warnings>0);
        Btn("WarningNext").Content="⚠   Проверить: "+warnings+"   →";
        Btn("WarningNext").IsEnabled=active;
        UpdateTile(index);
        QueueThumbs();
        Btn("Prev").IsEnabled=index>0;
        Btn("Next").IsEnabled=index+1<pages.Length;
        pageNo.Text=(index+1).ToString();
        Label("Total").Text="из "+pages.Length;
        Label("Count").Text=original?"Оригинал":"На странице: "+Current.boxes.Count+"   ·   Всего: "+Total;
        Label("Hint").Text=original?"Маски скрыты. Вернитесь к маскам для редактирования.":
            (Attention(index)?Warning(index)+".  ":"")+(selected!=null?
            "Тяните за угол для изменения размера или за центр для перемещения. Delete — удалить.":
            "Выделите область мышью, чтобы скрыть её. Щёлкните по маске для правки.");
        Label("Hint").Foreground=original || Attention(index)?Amber:Ink;
    }
    void OptionChanged(object sender,RoutedEventArgs args) {
        Update();
        if(analyzed) Status(Mode()==profile?"Категории соответствуют последнему поиску.":"Настройки изменены. Чтобы обновить маски, повторите поиск.",Mode()!=profile);
    }
    async Task Run(string text,Func<Task> job,bool cancellable=false) {
        if(busy)return;
        busy=true;
        ResetDrag();
        Update();
        Status(text);
        Visible("Progress",true);
        Get<ProgressBar>("Progress").IsIndeterminate=true;
        Btn("Cancel").IsEnabled=thumbWork.IsCompleted;
        Visible("Cancel",cancellable);
        try { await thumbWork; Btn("Cancel").IsEnabled=true; await job(); }
        catch(Exception e) {
            Status(e.Message,true);
            #if TEST
            throw;
            #endif
        } finally {
            busy=false;
            Visible("Progress",false);
            Visible("Cancel",false);
            Update();
        }
    }
    void Progress(Result result) {
        win.Dispatcher.InvokeAsync(()=>{
            if(!busy || !Btn("Cancel").IsEnabled)return;
            Status(result.message);
            var bar=Get<ProgressBar>("Progress");
            bar.IsIndeterminate=result.total==0;
            if(result.total>0)bar.Value=100.0*result.done/result.total;
        });
    }
    async Task OpenInput(string path) {
        if(busy)return;
        if(IsAudio(path)){OpenAudio(path);return;}
        if(MatchesFormat(path,TextFiles)){await OpenText(path);return;}
        if(!MatchesFormat(path,"*.pdf;"+Pictures)) {
            Status("Выберите PDF, изображение, TXT, MD, LOG, DOCX, MP3 или WAV.",true);return;
        }
        SwitchMode(false);
        await OpenFile(path);
    }
    async Task OpenFile(string path) {
        if(busy || !Discard())return;
        await Run("Открываю документ…",async ()=>{
            path=LocalPath(path);
            await engine.Start();
            var data=await engine.Ask(new{op="open",path});
            file=path;
            index=0;
            selected=null;
            locked=new bool[data.count];
            pages=Enumerable.Range(0,data.count).Select(x=>new PageInfo()).ToArray();
            dirty=original=analyzed=false;
            review=pages.Select(p=>new ReviewPage()).ToArray();
            ShowPanel(false);
            RebuildResults();
            CreateTiles();
            Label("FileName").Text=Path.GetFileName(path);
            Label("FileKind").Text=Path.GetExtension(path).Substring(1).ToUpperInvariant();
            Label("FileName").ToolTip=path;
            Label("FileSize").Text=Size(data.size);
            Visible("Empty",false);
            Visible("Editor",true);
            win.UpdateLayout();
            await Refresh();
            Status(Picture && pages.Length>1?"Все страницы TIFF будут сохранены в PDF. Проверьте каждую страницу.":
                "Нажмите «Найти данные» или выделите области вручную.");
        });
    }
    async void Choose() {
        if(busy)return;
        var dialog = new OpenFileDialog {Filter=FileFilter,Title="Выберите файл на компьютере",Multiselect=false,CheckFileExists=true};
        if(dialog.ShowDialog(win)==true) await OpenInput(dialog.FileName);
    }
    async Task Refresh() {
        selected=null;
        bitmap=null;
        Get<Image>("Preview").Source=null;
        overlay.Children.Clear();
        zoom=1;
        var data=await engine.Ask(new{op="view",index,angle=Current.angle});
        var pic=Decode(data.image);
        bitmap=pic;
        Get<Image>("Preview").Source=pic;
        Scale(1);
        view.ScrollToHome();
        ShowTile(index);
    }
    async void Go(int i) {await Navigate(i);}
    async Task Navigate(int i) {
        if(busy || pages==null || i<0 || i>=pages.Length || (index==i && bitmap!=null)) {Update();return;}
        await Run("Открываю страницу…",async ()=>{
            int prior=index;
            index=i;
            UpdateTile(prior);
            await Refresh();
            SyncSelection();
            Status(original?"Показан оригинал страницы.":"Проверьте маски на каждой странице перед передачей документа.");
        });
    }
    async Task Scan() {
        if(busy || pages==null || Types().Length==0)return;
        if((analyzed || review.Any(p=>p.Reviewed)) && !Confirm("Обновить автоматические маски? Ручные правки сохранятся, отметки проверки страниц и история отмены сбросятся."))return;
        await Run("Подготовка к поиску…",async ()=>{
            var angles=pages.Select((p,i)=>locked[i]?(int?)p.angle:Tick("Auto")?null:(int?)0).ToArray();
            var data=await engine.Ask(new{op="scan",types=Types(),angles});
            ApplyScan(data.pages);
            profile=Mode();
            original=false;
            analyzed=true;
            dirty=Total>0 || review.Any(p=>p.Edited);
            var check=Enumerable.Range(0,pages.Length).Where(Attention).Select(i=>i+1).ToArray();
            await Refresh();
            ShowPanel(true);
            Status(check.Length>0?"Особенно внимательно проверьте страницы "+String.Join(", ",check.Take(18))+(check.Length>18?"…":"."):
                "Поиск завершён. Проверьте все страницы и при необходимости исправьте маски.");
        },true);
    }
    void ApplyScan(PageInfo[] found) {
        if(found==null || found.Length!=pages.Length)throw new InvalidDataException("Неверное число страниц.");
        selected=null;
        pages=found;
        for(int i=0;i<found.Length;i++) {
            review[i].Rescan(found[i]);
            UpdateTile(i);
        }
        RebuildResults();
    }
    async void SaveDialog() {
        if(busy || pages==null || Total==0 || original)return;
        var message=analyzed?(profile==Mode()?"":"Настройки поиска изменились, маски не пересчитаны.\n\n"):
            "Автоматический поиск не запускался. Применятся только ручные маски.\n\n";
        int warnings=Warnings;
        message+="Проверено страниц: "+review.Count(p=>p.Reviewed)+" из "+pages.Length+".\n";
        if(review.Any(p=>p.Removed))message+="Есть удалённые вручную маски. Проверьте открытые данные.\n";
        if(review.Any(p=>p.Uncovered))message+="Изменённые маски могут оставлять часть данных открытой.\n";
        if(warnings>0) message+="Страниц для особой проверки — "+warnings+".\n\n";
        bool single=Picture && pages.Length==1;
        message+=Picture?(single?"Проверьте изображение. Исходные метаданные не переносятся. ":"Все страницы TIFF будут сохранены в PDF. "):
            "Проверены все страницы? Копия будет состоять из изображений без текстового слоя, комментариев и вложений. ";
        if(!Confirm(message+"Удалить маски из готовой копии будет нельзя.\n\nСохранить копию?"))return;
        var dialog=new SaveFileDialog { Title="Сохраните под новым именем",
            Filter=(single?"PNG|*.png|JPEG|*.jpg;*.jpeg|WebP|*.webp|BMP|*.bmp|TIFF|*.tif;*.tiff|":"")+"Документ PDF|*.pdf",
            AddExtension=true, OverwritePrompt=false, InitialDirectory=Path.GetDirectoryName(file),
            FileName=Picture?"Обезличенная копия":Path.GetFileNameWithoutExtension(file)+"_обезличено"};
        if(dialog.ShowDialog(win)==true)await Save(dialog.FileName);
    }
    async Task Save(string path) {
        await Run("Готовлю отдельную копию…",async ()=>{
            path=LocalPath(path);
            var result=await engine.Ask(new{op="save",path,pages=pages.Select(p=>new{p.angle,p.boxes}).ToArray(),cap=!Picture && Tick("Cap")});
            dirty=false;
            Status("Сохранено · "+ Size(result.size)+(result.dpi>0?" · "+result.dpi+" dpi":"")+"   "+path);
        },true);
    }

    void Scale(double level) {
        if(bitmap==null)return;
        zoom=Math.Min(5,Math.Max(1,level));
        double fit=Math.Min(Math.Max(1,view.ActualWidth-26)/bitmap.PixelWidth,Math.Max(1,view.ActualHeight-26)/bitmap.PixelHeight);
        paper.Width=Math.Max(1,Math.Floor(fit*bitmap.PixelWidth*zoom));
        paper.Height=Math.Max(1,Math.Floor(fit*bitmap.PixelHeight*zoom));
        Btn("Fit").Content=Math.Round(zoom*100)+" %";
        Btn("Minus").IsEnabled=zoom>1;
        Btn("Plus").IsEnabled=zoom<5;
        Draw();
    }
    void Position(Box rect, double[] b) {
        Canvas.SetLeft(rect,b[0]*paper.Width);
        Canvas.SetTop(rect,b[1]*paper.Height);
        rect.Width=(b[2]-b[0])*paper.Width;
        rect.Height=(b[3]-b[1])*paper.Height;
    }
    void Draw() {
        ResetDrag();
        overlay.Children.Clear();
        if(pages==null || original || bitmap==null)return;
        foreach(var b in Current.boxes) {
            var rect=new Box{Fill=Brushes.Black,Cursor=Cursors.SizeAll,Tag=b,
                ToolTip="Выбрать или переместить маску. Delete — удалить."};
            Position(rect,b);
            overlay.Children.Add(rect);
        }
        if(selected==null)return;
        var entry=entries.FirstOrDefault(item=>item.Page==index && item.Areas.Contains(selected));
        if(entry!=null)foreach(var b in entry.Areas.Where(a=>a!=selected)) {
            var outline=new Box{Stroke=SelectedEdge,StrokeThickness=1.5,IsHitTestVisible=false};
            Position(outline,b);
            overlay.Children.Add(outline);
        }
        var focus=new Box{Stroke=Brushes.Turquoise,StrokeThickness=2,IsHitTestVisible=false};
        Position(focus, selected);
        overlay.Children.Add(focus);
        for(int i=0;i<4;i++) {
            var grip=new Box{Fill=Brushes.White,Stroke=Jade,StrokeThickness=1.6,
                Width=9,Height=9,Tag=i,Cursor=i==0||i==3?Cursors.SizeNWSE:Cursors.SizeNESW};
            Canvas.SetLeft(grip,selected[(i&1)*2]*paper.Width-4.5);
            Canvas.SetTop(grip,selected[1+(i&2)]*paper.Height-4.5);
            overlay.Children.Add(grip);
        }
    }
    void Edited() {
        dirty=true;
        RebuildResults();
        Draw(); Update();
        Status("Правки сохранятся при повторном поиске. Ctrl+Z отменяет последнюю правку на странице.");
    }
    void Undo() {
        if(busy || original || pages==null || !State.CanUndo)return;
        selected=null;
        State.Undo(Current);
        Edited();
    }
    void RemoveSelected() {
        if(busy || original || selected==null || pages==null)return;
        State.Change(Current,selected,null);
        selected=null;
        Edited();
    }
    Point Relative(Point p) {
        return new Point(Math.Max(0,Math.Min(1,p.X/paper.Width)),Math.Max(0,Math.Min(1,p.Y/paper.Height)));
    }
    double[] Bounds(Point end) {
        Point s=start.Value, e=Relative(end);
        if(selected==null)return new[]{Math.Min(s.X,e.X),Math.Min(s.Y,e.Y),Math.Max(s.X,e.X),Math.Max(s.Y,e.Y)};
        double dx=e.X-s.X,dy=e.Y-s.Y;
        var b=(double[])selected.Clone();
        if(handle<0) {
            dx=Math.Max(-b[0],Math.Min(1-b[2],dx));
            dy=Math.Max(-b[1],Math.Min(1-b[3],dy));
            b[0]=Math.Max(0,b[0]+dx); b[2]=Math.Min(1,b[2]+dx);
            b[1]=Math.Max(0,b[1]+dy); b[3]=Math.Min(1,b[3]+dy);
        } else {
            int x=(handle&1)*2,y=1+(handle&2);
            b[x]=Math.Min(1,Math.Max(0,b[x]+dx));
            b[y]=Math.Min(1,Math.Max(0,b[y]+dy));
        }
        return b;
    }
    void ResetDrag() {
        start=null;
        if(temp!=null)overlay.Children.Remove(temp);
        temp=null;
        if(overlay.IsMouseCaptured)overlay.ReleaseMouseCapture();
    }
    void Begin(Point point, Box hit=null) {
        if(busy || original || bitmap==null)return;
        handle=hit!=null && hit.Tag is int?(int)hit.Tag:-1;
        if(handle<0) selected=hit==null?null:hit.Tag as double[];
        Draw();
        SyncSelection();
        Update();
        start=Relative(point);
        temp=new Box{Fill=Brushes.Black,Opacity=.62,Stroke=Brushes.Turquoise,StrokeThickness=2,IsHitTestVisible=false};
        overlay.Children.Add(temp);
    }
    void Move(Point point) {
        if(!start.HasValue)return;
        var b=Bounds(point);
        if(b[2]>b[0] && b[3]>b[1])Position(temp,b);
    }
    void End(Point point) {
        if(!start.HasValue)return;
        double[] b=Bounds(point);
        var end=Relative(point);
        bool moved=Math.Abs(end.X-start.Value.X)*paper.Width>=2 || Math.Abs(end.Y-start.Value.Y)*paper.Height>=2;
        ResetDrag();
        if(!moved || (b[2]-b[0])*paper.Width<2 || (b[3]-b[1])*paper.Height<2)return;
        State.Change(Current,selected,b);
        selected=b;
        Edited();
    }
    async Task Rotate() {
        await Run("Поворот страницы…",async ()=>{
            selected=null;
            locked[index]=true;
            State.Rotate(Current);
            RebuildResults();
            dirty=true;
            await Refresh();
            Status("Установлен ручной поворот страницы. Для нового распознавания повторите поиск.");
        });
    }
    Window AboutWindow() {
        var content=(FrameworkElement)((DataTemplate)win.Resources["AboutPanel"]).LoadContent();
        var version=typeof(Desktop).Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>();
        ((TextBlock)content.FindName("Version")).Text=version.InformationalVersion+"   ·   Windows x64";
        return new Window {
            Title="О программе", Owner=win.IsLoaded ? win : null, Content=content, Width=460,
            ResizeMode=ResizeMode.NoResize, ShowInTaskbar=false, SizeToContent=SizeToContent.Height,
            WindowStartupLocation=WindowStartupLocation.CenterOwner, FontFamily=win.FontFamily
        };
    }
    Desktop() {
        using(var stream=LocalEngine.Resource("Main.xaml")) win=(Window)XamlReader.Load(stream);
        win.Width=Math.Min(win.Width,SystemParameters.WorkArea.Width);
        win.Height=Math.Min(win.Height,SystemParameters.WorkArea.Height);
        overlay=Get<Canvas>("Overlay");
        paper=Get<Grid>("Paper");
        view=Get<ScrollViewer>("Viewport");
        pageNo=Get<TextBox>("PageNo");
        engine.Progress=Progress;
        WireReview();
        WireAudio();
        Btn("About").Click+=(s,e)=>AboutWindow().ShowDialog();
        view.SizeChanged+=(s,e)=>{if(!start.HasValue)Scale(zoom);};
        Btn("Open").Click+=(s,e)=>Choose();
        Btn("Choose").Click+=(s,e)=>Choose();
        Btn("Scan").Click+=async (s,e)=>await Scan();
        Btn("Save").Click+=(s,e)=>SaveDialog();
        Btn("Cancel").Click+=async (s,e)=>{
            Btn("Cancel").IsEnabled=false;
            if(audioMode){CancelAudio();return;}
            Status("Остановка после текущей операции…");
            try {await engine.Send(new{op="cancel"});} catch {Status("Обработчик завершён.",true);}
        };
        Btn("Reveal").Click+=(s,e)=>{ original=!original;selected=null;SyncSelection();Draw();Update(); };
        Btn("Rotate").Click+=async (s,e)=>await Rotate();
        Btn("Undo").Click+=(s,e)=>Undo();
        Btn("Next").Click+=(s,e)=>Go(index+1);
        Btn("Prev").Click+=(s,e)=>Go(index-1);
        Btn("Plus").Click+=(s,e)=>Scale(zoom*1.33);
        Btn("Minus").Click+=(s,e)=>Scale(zoom/1.33);
        Btn("Fit").Click+=(s,e)=>Scale(1);
        overlay.MouseLeftButtonDown+=(s,e)=>{
            overlay.Focus();
            Begin(e.GetPosition(overlay),e.OriginalSource as Box);
            if(start.HasValue)overlay.CaptureMouse();
        };
        overlay.MouseMove+=(s,e)=>{Move(e.GetPosition(overlay));};
        overlay.MouseLeftButtonUp+=(s,e)=>End(e.GetPosition(overlay));
        overlay.LostMouseCapture+=(s,e)=>ResetDrag();
        Get<StackPanel>("Settings").AddHandler(CheckBox.CheckedEvent,new RoutedEventHandler(OptionChanged));
        Get<StackPanel>("Settings").AddHandler(CheckBox.UncheckedEvent,new RoutedEventHandler(OptionChanged));
        pageNo.KeyDown+=(s,e)=>{if(e.Key==Key.Enter){int n; if(int.TryParse(pageNo.Text,out n))Go(n-1);else Update();}};
        pageNo.LostKeyboardFocus+=(s,e)=>pageNo.Text=(index+1).ToString();
        win.PreviewKeyDown+=(s,e)=>{
            if(busy)return;
            if(audioMode) {
                if(Keyboard.Modifiers==ModifierKeys.Control) {
                    if(e.Key==Key.O){PickAudio();e.Handled=true;}
                    if(e.Key==Key.S){SaveAudioDialog();e.Handled=true;}
                }
                return;
            }
            if(e.Key==Key.Escape){ResetDrag();selected=null;Draw();SyncSelection();Update();}
            if(e.Key==Key.Delete && !pageNo.IsKeyboardFocusWithin && selected!=null){RemoveSelected();e.Handled=true;}
            if(Keyboard.Modifiers==ModifierKeys.Control) {
                if(e.Key==Key.O)Choose();
                if(e.Key==Key.Z && !pageNo.IsKeyboardFocusWithin){Undo();e.Handled=true;}
                if(e.Key==Key.S)SaveDialog();
            }
            if(e.Key==Key.PageDown){Go(index+1);e.Handled=true;}
            if(e.Key==Key.PageUp){Go(index-1);e.Handled=true;}
        };
        win.PreviewDragOver+=(s,e)=>{ e.Effects=!busy && e.Data.GetDataPresent(DataFormats.FileDrop)?DragDropEffects.Copy:DragDropEffects.None; e.Handled=true; };
        win.PreviewDrop+=async (s,e)=>{
            e.Handled=true;
            if(busy)return;
            var files=e.Data.GetData(DataFormats.FileDrop) as string[];
            if(files!=null && files.Length==1)await OpenInput(files[0]);
            else Status("Перетащите один файл за раз.",true);
        };
        win.Closing+=(s,e)=>{
            if(busy){Status("Дождитесь завершения операции или нажмите «Остановить».");e.Cancel=true;}
            else if(!DiscardAudio() || !Discard())e.Cancel=true;
        };
        win.Closed+=(s,e)=>engine.Dispose();
        Update();
    }
    #if !TEST
    [STAThread] static void Main(string[] args) {
        try {
            var app=new Application();
            var desktop=new Desktop();
            if(args.Length==1) desktop.win.Loaded+=async(s,e)=>await desktop.OpenInput(args[0]);
            using (new System.Threading.Mutex(false, "AnonymizerPDF.Running.x64"))
                app.Run(desktop.win);
        } catch(Exception e) {MessageBox.Show("Ошибка приложения. "+e.Message,"Анонимайзер PDF");}
    }
    #endif
}
