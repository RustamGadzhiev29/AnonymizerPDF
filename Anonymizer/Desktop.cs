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
[assembly: AssemblyVersion("0.1.0.0")]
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
    int index;
    double zoom=1;
    bool busy,dirty,original,analyzed;
    PageInfo[] pages;
    bool[] locked;
    string profile;
    BitmapImage bitmap;
    PageInfo Current {get{return pages[index];}}
    int Total {get{return pages==null?0:pages.Sum(p=>p.boxes.Count);}}
    readonly Stack<List<double[]>> history = new Stack<List<double[]>>();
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
        bool active=pages!=null && !busy;
        bool ready=active && bitmap!=null;
        Btn("Open").IsEnabled=Btn("Choose").IsEnabled=!busy;
        Btn("Scan").IsEnabled=active && Types().Length>0;
        Btn("Scan").Content=analyzed?"Повторить поиск":"Найти данные";
        Get<StackPanel>("Settings").IsEnabled=!busy;
        Get<DockPanel>("Tools").IsEnabled=ready;
        Get<StackPanel>("Nav").IsEnabled=active;
        overlay.IsHitTestVisible=ready && !original;
        Btn("Undo").IsEnabled=!original && history.Count>0;
        Btn("Reveal").Content=original?"К маскам":"Оригинал";
        Btn("Save").IsEnabled=ready && Total>0 && !original;
        Label("CapHelp").Text=Tick("Cap")?"При сжатии разрешение копии может снизиться до 150 dpi.":"Копия в 300 dpi может оказаться больше оригинала.";
        if(pages==null)return;
        Btn("Prev").IsEnabled=index>0;
        Btn("Next").IsEnabled=index+1<pages.Length;
        pageNo.Text=(index+1).ToString();
        Label("Total").Text="из "+pages.Length;
        Label("Count").Text=original?"Оригинал · маски скрыты":"Масок на странице — "+Current.boxes.Count+"    ·    Во всём PDF — "+Total;
        Label("Hint").Text=original?"Нажмите «К маскам», чтобы продолжить редактирование.":
            (String.IsNullOrEmpty(Current.note)?"":Current.note+".  ")+"Выделите мышью область, чтобы скрыть её. Щелчок по маске удаляет её.";
        Label("Hint").Foreground=original || !String.IsNullOrEmpty(Current.note)?Brushes.SaddleBrown:Brushes.SlateGray;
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
        Btn("Cancel").IsEnabled=true;
        Visible("Cancel",cancellable);
        try { await job(); }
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
    async Task OpenFile(string path) {
        if(busy || !Discard())return;
        await Run("Открываю документ…",async ()=>{
            await engine.Start();
            var data=await engine.Ask(new{op="open",path});
            file=path;
            index=0;
            history.Clear();
            locked=new bool[data.count];
            pages=Enumerable.Range(0,data.count).Select(x=>new PageInfo()).ToArray();
            dirty=original=analyzed=false;
            Label("FileName").Text=Path.GetFileName(path);
            Label("FileName").ToolTip=path;
            Label("FileSize").Text=Size(data.size);
            Visible("Empty",false);
            Visible("Editor",true);
            win.UpdateLayout();
            await Refresh();
            Status("Нажмите «Найти данные» для проверки всего PDF или выделите области вручную.");
        });
    }
    async void Choose() {
        if(busy)return;
        var dialog = new OpenFileDialog {Filter="Документы PDF|*.pdf",Title="Выберите PDF на компьютере",Multiselect=false,CheckFileExists=true};
        if(dialog.ShowDialog(win)==true) await OpenFile(dialog.FileName);
    }
    async Task Refresh() {
        bitmap=null;
        Get<Image>("Preview").Source=null;
        overlay.Children.Clear();
        zoom=1;
        var data=await engine.Ask(new{op="view",index,angle=Current.angle});
        var pic = new BitmapImage();
        using (var stream=new MemoryStream(Convert.FromBase64String(data.image))) {
            pic.BeginInit();
            pic.CacheOption=BitmapCacheOption.OnLoad;
            pic.StreamSource=stream;
            pic.EndInit();
            pic.Freeze();
        }
        bitmap=pic;
        Get<Image>("Preview").Source=pic;
        Scale(1);
        view.ScrollToHome();
    }
    async void Go(int i) {
        if(busy || pages==null || i<0 || i>=pages.Length || index==i) {Update();return;}
        await Run("Открываю страницу…",async ()=>{
            index=i;
            history.Clear();
            await Refresh();
            Status(original?"Показан оригинал страницы.":"Проверьте маски на каждой странице перед передачей документа.");
        });
    }
    async Task Scan() {
        if(busy || pages==null || Types().Length==0)return;
        if((dirty || Total>0) && !Confirm("Новый поиск заменит текущие маски, включая ручные правки. Продолжить?"))return;
        await Run("Подготовка к поиску…",async ()=>{
            var angles=pages.Select((p,i)=>locked[i]?(int?)p.angle:Tick("Auto")?null:(int?)0).ToArray();
            var data=await engine.Ask(new{op="scan",types=Types(),angles});
            pages=data.pages;
            profile=Mode();
            original=false;
            analyzed=true;
            dirty=Total>0;
            history.Clear();
            var check=pages.Select((p,i)=>String.IsNullOrEmpty(p.note)?0:i+1).Where(i=>i>0).ToArray();
            await Refresh();
            Status(check.Length>0?"Особенно внимательно проверьте страницы "+String.Join(", ",check.Take(18))+(check.Length>18?"…":"."):
                "Поиск завершён. Проверьте все страницы и при необходимости исправьте маски.");
        },true);
    }
    async void SaveDialog() {
        if(busy || pages==null || Total==0 || original)return;
        var message=analyzed?(profile==Mode()?"":"Настройки поиска изменились, маски не пересчитаны.\n\n"):
            "Автоматический поиск не запускался. Применятся только ручные маски.\n\n";
        int warnings=pages.Count(p=>!String.IsNullOrEmpty(p.note));
        if(warnings>0) message+="Страниц для особой проверки — "+warnings+".\n\n";
        if(!Confirm(message+"Проверены все страницы? Копия будет состоять из изображений без текстового слоя, комментариев и вложений. Удалить маски из готовой копии будет нельзя.\n\nСохранить копию?"))return;
        var dialog=new SaveFileDialog { Title="Сохраните под новым именем", Filter="Документ PDF|*.pdf",
            AddExtension=true, DefaultExt=".pdf", OverwritePrompt=false, InitialDirectory=Path.GetDirectoryName(file),
            FileName=Path.GetFileNameWithoutExtension(file)+"_обезличено.pdf"};
        if(dialog.ShowDialog(win)==true)await Save(dialog.FileName);
    }
    async Task Save(string path) {
        await Run("Готовлю отдельную копию…",async ()=>{
            var result=await engine.Ask(new{op="save",path,pages,cap=Tick("Cap")});
            dirty=false;
            Status("Сохранено · "+ Size(result.size)+" · "+result.dpi+" dpi   "+path);
        },true);
    }

    void Scale(double level) {
        if(bitmap==null)return;
        zoom=Math.Min(5,Math.Max(1,level));
        double fit=Math.Min(Math.Max(1,view.ActualWidth-26)/bitmap.PixelWidth,Math.Max(1,view.ActualHeight-26)/bitmap.PixelHeight);
        paper.Width=Math.Max(1,Math.Floor(fit*bitmap.PixelWidth*zoom));
        paper.Height=Math.Max(1,Math.Floor(fit*bitmap.PixelHeight*zoom));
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
            var rect=new Box {Fill=Brushes.Black, Cursor=Cursors.Hand, ToolTip="Щёлкните, чтобы убрать эту маску"};
            Position(rect,b);
            rect.MouseLeftButtonDown+=(s,e)=>{
                e.Handled=true;
                if(busy || original)return;
                history.Push(Current.boxes.ToList());
                Current.boxes.Remove(b);
                Edited();
            };
            overlay.Children.Add(rect);
        }
    }
    void Edited() {
        dirty=true;
        Draw(); Update();
        Status("Ручная правка применена. Ctrl+Z отменяет её до перехода на другую страницу.");
    }
    void Undo() {
        if(busy || original || history.Count==0)return;
        Current.boxes=history.Pop();
        Edited();
    }
    Point Relative(Point p) {
        return new Point(Math.Max(0,Math.Min(1,p.X/paper.Width)),Math.Max(0,Math.Min(1,p.Y/paper.Height)));
    }
    double[] Bounds(Point end) {
        Point s=start.Value, e=Relative(end);
        return new[]{Math.Min(s.X,e.X),Math.Min(s.Y,e.Y),Math.Max(s.X,e.X),Math.Max(s.Y,e.Y)};
    }
    void ResetDrag() {
        start=null;
        if(temp!=null)overlay.Children.Remove(temp);
        temp=null;
        if(overlay.IsMouseCaptured)overlay.ReleaseMouseCapture();
    }
    void Begin(Point point) {
        if(busy || original || bitmap==null)return;
        start=Relative(point);
        temp=new Box{Fill=Brushes.Black,Opacity=.6,Stroke=Brushes.Turquoise,StrokeThickness=1};
        overlay.Children.Add(temp);
    }
    void End(Point point) {
        if(!start.HasValue)return;
        double[] b=Bounds(point);
        ResetDrag();
        if((b[2]-b[0])*paper.Width<2 || (b[3]-b[1])*paper.Height<2)return;
        history.Push(Current.boxes.ToList());
        Current.boxes.Add(b);
        Edited();
    }
    async Task Rotate() {
        await Run("Поворот страницы…",async ()=>{
            history.Clear();
            locked[index]=true;
            Current.angle=(Current.angle+90)%360;
            Current.boxes=Current.boxes.Select(b=>new[]{1-b[3],b[0],1-b[1],b[2]}).ToList();
            dirty=true;
            await Refresh();
            Status("Установлен ручной поворот страницы. Для нового распознавания повторите поиск.");
        });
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
        view.SizeChanged+=(s,e)=>Scale(zoom);
        Btn("Open").Click+=(s,e)=>Choose();
        Btn("Choose").Click+=(s,e)=>Choose();
        Btn("Scan").Click+=async (s,e)=>await Scan();
        Btn("Save").Click+=(s,e)=>SaveDialog();
        Btn("Cancel").Click+=async (s,e)=>{
            Btn("Cancel").IsEnabled=false;
            Status("Остановка после текущей операции…");
            try {await engine.Send(new{op="cancel"});} catch {Status("Обработчик завершён.",true);}
        };
        Btn("Reveal").Click+=(s,e)=>{ original=!original;Draw();Update(); };
        Btn("Rotate").Click+=async (s,e)=>await Rotate();
        Btn("Undo").Click+=(s,e)=>Undo();
        Btn("Next").Click+=(s,e)=>Go(index+1);
        Btn("Prev").Click+=(s,e)=>Go(index-1);
        Btn("Plus").Click+=(s,e)=>Scale(zoom*1.33);
        Btn("Minus").Click+=(s,e)=>Scale(zoom/1.33);
        Btn("Fit").Click+=(s,e)=>Scale(1);
        overlay.MouseLeftButtonDown+=(s,e)=>{ Begin(e.GetPosition(overlay)); if(start.HasValue) overlay.CaptureMouse(); };
        overlay.MouseMove+=(s,e)=>{if(start.HasValue)Position(temp,Bounds(e.GetPosition(overlay)));};
        overlay.MouseLeftButtonUp+=(s,e)=>End(e.GetPosition(overlay));
        overlay.LostMouseCapture+=(s,e)=>ResetDrag();
        Get<StackPanel>("Settings").AddHandler(CheckBox.CheckedEvent,new RoutedEventHandler(OptionChanged));
        Get<StackPanel>("Settings").AddHandler(CheckBox.UncheckedEvent,new RoutedEventHandler(OptionChanged));
        pageNo.KeyDown+=(s,e)=>{if(e.Key==Key.Enter){int n; if(int.TryParse(pageNo.Text,out n))Go(n-1);else Update();}};
        pageNo.LostKeyboardFocus+=(s,e)=>pageNo.Text=(index+1).ToString();
        win.PreviewKeyDown+=(s,e)=>{
            if(busy)return;
            if(e.Key==Key.Escape)ResetDrag();
            if(Keyboard.Modifiers==ModifierKeys.Control) {
                if(e.Key==Key.O)Choose();
                if(e.Key==Key.Z)Undo();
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
            if(files!=null && files.Length==1)await OpenFile(files[0]);
            else Status("Перетащите один PDF за раз.",true);
        };
        win.Closing+=(s,e)=>{
            if(busy){Status("Дождитесь завершения операции или нажмите «Остановить».");e.Cancel=true;}
            else if(!Discard())e.Cancel=true;
        };
        win.Closed+=(s,e)=>engine.Dispose();
        Update();
    }
    #if !TEST
    [STAThread] static void Main(string[] args) {
        try {
            var app=new Application();
            var desktop=new Desktop();
            if(args.Length==1) desktop.win.Loaded+=async(s,e)=>await desktop.OpenFile(args[0]);
            app.Run(desktop.win);
        } catch(Exception e) {MessageBox.Show("Ошибка приложения. "+e.Message,"Анонимайзер PDF");}
    }
    #endif
}
