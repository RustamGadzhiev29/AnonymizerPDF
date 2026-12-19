using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using System.Threading.Tasks;
using Box = System.Windows.Shapes.Rectangle;

// Edits are immutable snapshots. Source is null for a new mask, Bounds is
// null for an explicit removal. Never suppress a nearby but different match.
sealed class ReviewMask {
    public readonly double[] Source, Bounds;
    public readonly string Kind;
    public ReviewMask(double[] source, double[] bounds, string kind) {
        Source=source; Bounds=bounds; Kind=kind;
    }
    public static double[] Turn(double[] b) {
        return b==null ? null : new[]{1-b[3],b[0],1-b[1],b[2]};
    }
    public ReviewMask Rotated() {return new ReviewMask(Turn(Source),Turn(Bounds),Kind);}
    public bool Replaces(ReviewMask other) {
        return Kind==other.Kind && Source!=null && other.Source!=null &&
            Enumerable.Range(0,4).All(i=>Math.Abs(Source[i]-other.Source[i])<0.000001);
    }
}

sealed class ReviewPage {
    public List<ReviewMask> Masks = new List<ReviewMask>();
    public bool Reviewed;
    public int Angle;
    List<ReviewMask> automatic=new List<ReviewMask>();
    List<ReviewMask> edits=new List<ReviewMask>();
    readonly Stack<List<ReviewMask>> history=new Stack<List<ReviewMask>>();
    public bool CanUndo { get{return history.Count>0;} }
    public bool Edited { get{return edits.Count>0;} }
    public bool Removed { get{return edits.Any(m=>m.Bounds==null);} }
    public bool Uncovered {
        get {return edits.Any(m=>m.Source!=null && m.Bounds!=null &&
            (m.Bounds[0]>m.Source[0]+1e-6 || m.Bounds[1]>m.Source[1]+1e-6 ||
             m.Bounds[2]<m.Source[2]-1e-6 || m.Bounds[3]<m.Source[3]-1e-6));}
    }
    public bool Manual(ReviewMask mask) {return edits.Contains(mask);}

    void Rebuild(PageInfo page) {
        Masks=automatic.Where(a=>!edits.Any(e=>e.Replaces(a)))
            .Concat(edits.Where(e=>e.Bounds!=null)).ToList();
        page.boxes=Masks.Select(m=>m.Bounds).ToList();
        page.kinds=Masks.Select(m=>m.Kind).ToArray();
        Reviewed=false;
    }
    public void Rescan(PageInfo page) {
        int turns=((page.angle-Angle+360)%360)/90;
        for(int i=0;i<turns;i++) edits=edits.Select(m=>m.Rotated()).ToList();
        Angle=page.angle;
        history.Clear();
        automatic=page.boxes.Select((b,i)=>new ReviewMask(b,b,
            page.kinds!=null && i<page.kinds.Length?page.kinds[i]:"OTHER")).ToList();
        Rebuild(page);
    }
    public void Rotate(PageInfo page) {
        Angle=page.angle=(Angle+90)%360;
        automatic=automatic.Select(m=>m.Rotated()).ToList();
        edits=edits.Select(m=>m.Rotated()).ToList();
        history.Clear();
        Rebuild(page);
    }
    public void Change(PageInfo page, double[] before, double[] after) {
        var prior=before==null?null:Masks.First(m=>m.Bounds==before);
        history.Push(edits);
        edits=edits.Where(m=>m!=prior).ToList();
        var source=prior==null?null:prior.Source;
        if(source!=null || after!=null)
            edits.Add(new ReviewMask(source,after,prior==null?"MANUAL":prior.Kind));
        Rebuild(page);
    }
    public void Undo(PageInfo page) {
        if(!CanUndo)return;
        edits=history.Pop();
        Rebuild(page);
    }
}

public sealed class ReviewEntry {
    public string Title {get;set;}
    public string Detail {get;set;}
    public string Number {get;set;}
    public Brush Accent {get;set;}
    public int Page;
    public List<double[]> Areas = new List<double[]>();
}

partial class Desktop {
    ReviewPage[] review;
    ReviewPage State { get{return review[index];} }
    double[] selected;
    int handle;
    bool updatingList;
    bool showResults;
    Task thumbWork=Task.FromResult(0);
    readonly DispatcherTimer thumbTimer=new DispatcherTimer();
    static readonly Brush Jade=new SolidColorBrush(Color.FromRgb(0,117,102));
    static readonly Brush Amber=new SolidColorBrush(Color.FromRgb(164,83,14));
    static readonly Brush Ink=new SolidColorBrush(Color.FromRgb(41,64,88));
    static readonly Brush Pale=new SolidColorBrush(Color.FromRgb(224,245,239));
    static readonly Brush SelectedEdge=new SolidColorBrush(Color.FromRgb(17,164,148));
    ReviewEntry[] entries=new ReviewEntry[0];
    ListBox Matches {get{return Get<ListBox>("Matches");}}
    string Category(string k) {
        switch(k) {
        case "PERSON":return "ФИО";
        case "PASSPORT":return "Паспорт";
        case "LOCATION":return "Адрес или место";
        case "PHONE_NUMBER":return "Телефон";
        case "EMAIL_ADDRESS":return "Электронная почта";
        case "INN":return "ИНН";
        case "SNILS":return "СНИЛС";
        case "CREDIT_CARD":return "Банковская карта";
        case "BANK_ACCOUNT":return "Счёт";
        case "MANUAL":return "Ручная маска";
        default:return "Данные";
        }
    }
    void ShowPanel(bool results) {
        showResults=results && pages!=null;
        Visible("SettingsView",!showResults);
        Visible("ReviewView",showResults);
        foreach(string id in new[]{"SettingsTab","ReviewTab"}) {
            bool on=showResults==(id=="ReviewTab");
            Btn(id).Background=on?Brushes.White:Brushes.Transparent;
            Btn(id).Foreground=on?Jade:Brushes.SlateGray;
            Btn(id).BorderBrush=on?Brushes.LightGray:Brushes.Transparent;
        }
        if(showResults) SyncSelection();
    }
    string Warning(int i) {
        var note=pages[i].note??"";
        if(review[i].Removed)note+=(note.Length>0?" · ":"")+"Маска удалена вручную";
        if(review[i].Uncovered)note+=(note.Length>0?" · ":"")+"Проверьте границы изменённой маски";
        return note;
    }
    bool Attention(int i) {return !review[i].Reviewed && Warning(i).Length!=0;}
    int Warnings {get{return Enumerable.Range(0,pages.Length).Count(Attention);}}
    void NextWarning() {
        for(int k=1;k<=pages.Length;k++) {
            int i=(index+k)%pages.Length;
            if(!Attention(i))continue;
            if(i!=index)Go(i);
            else {
                original=false;
                selected=null;
                SyncSelection();
                Scale(1);
                Update();
                Status("Страница "+(i+1)+". "+Warning(i)+". После проверки нажмите «Отметить».",true);
            }
            return;
        }
    }
    void RebuildResults() {
        var list=new List<ReviewEntry>();
        for(int i=0;i<review.Length;i++) {
            int n=0;
            foreach(var m in review[i].Masks.OrderBy(a=>a.Bounds[1]).ThenBy(a=>a.Bounds[0])) {
                var kind=Category(m.Kind);
                bool manual=review[i].Manual(m);
                var row=manual?null:list.LastOrDefault();
                if(row!=null && row.Page==i && row.Title==kind && row.Accent!=Jade) {
                    var a=row.Areas.Last(); var b=m.Bounds;
                    double h=Math.Min(a[3]-a[1],b[3]-b[1]);
                    double gap=Math.Max(a[0],b[0])-Math.Min(a[2],b[2]);
                    if(Math.Min(a[3],b[3])-Math.Max(a[1],b[1])<h*.55 || gap>.045) row=null;
                } else row=null;
                if(row==null) {
                    row=new ReviewEntry {Page=i,Title=kind,Number=(++n).ToString("00"),
                        Accent=manual?Jade:Ink};
                    list.Add(row);
                }
                row.Areas.Add(m.Bounds);
                row.Detail="Стр. "+(i+1)+(manual?"   ·   Вручную":"   ·   Областей: "+row.Areas.Count);
            }
        }
        entries=list.ToArray();
        updatingList=true;
        Matches.ItemsSource=entries;
        updatingList=false;
        Label("FoundTitle").Text="Группы масок  ·  "+entries.Length;
        Btn("ReviewTab").Content="Маски  "+Total;
        Visible("NoResults",entries.Length==0);
        SyncSelection();
    }
    void SyncSelection() {
        if(!showResults || pages==null)return;
        updatingList=true;
        var row=selected==null?null:entries.FirstOrDefault(r=>r.Page==index && r.Areas.Contains(selected));
        Matches.SelectedItem=row;
        var visible=row??entries.FirstOrDefault(r=>r.Page==index);
        if(visible!=null) Matches.ScrollIntoView(visible);
        updatingList=false;
    }
    async void Jump(ReviewEntry row) {
        if(busy || row==null || updatingList)return;
        original=false;
        if(index!=row.Page || bitmap==null)await Navigate(row.Page);
        if(index!=row.Page || bitmap==null || !Current.boxes.Contains(row.Areas[0]))return;
        selected=row.Areas.OrderBy(b=>b[0]).First();
        SyncSelection();
        Scale(Math.Max(zoom,1.6));
        Update();
        view.UpdateLayout();
        double cx=(row.Areas.Min(b=>b[0])+row.Areas.Max(b=>b[2]))/2;
        double cy=(row.Areas.Min(b=>b[1])+row.Areas.Max(b=>b[3]))/2;
        view.ScrollToHorizontalOffset(cx*paper.Width-view.ViewportWidth/2+12);
        view.ScrollToVerticalOffset(cy*paper.Height-view.ViewportHeight/2+12);
    }

    void WireReview() {
        Btn("ReviewTab").Click+=(s,e)=>ShowPanel(true);
        Btn("SettingsTab").Click+=(s,e)=>ShowPanel(false);
        Btn("Remove").Click+=(s,e)=>RemoveSelected();
        Btn("WarningNext").Click+=(s,e)=>NextWarning();
        Btn("Reviewed").Click+=(s,e)=>{
            State.Reviewed=!State.Reviewed;
            Update();
            Status("Страница "+(index+1)+(State.Reviewed?" проверена.":" снова ожидает проверки."));
        };
        Matches.SelectionChanged+=(s,e)=>Jump(Matches.SelectedItem as ReviewEntry);
        thumbTimer.Interval=TimeSpan.FromMilliseconds(55);
        thumbTimer.Tick+=(s,e)=>LoadVisible();
        Get<ScrollViewer>("PageScroll").ScrollChanged+=(s,e)=>QueueThumbs();
        win.Closed+=(s,e)=>{closed=true;thumbTimer.Stop();};
        ShowPanel(false);
    }
}

partial class Desktop {
    const int TileHeight=148;
    bool closed;
    sealed class Tile {
        public Button Button;
        public TextBlock Caption;
        public Image Picture;
        public BitmapSource Raw;
        public int Angle;
        public bool Failed;
    }
    Tile[] tiles;
    void CreateTiles() {
        var panel=Get<StackPanel>("PageStack");
        panel.Children.Clear();
        tiles=new Tile[pages.Length];
        for(int i=0;i<pages.Length;i++) {
            int target=i;
            var tile=new Tile();
            tiles[i]=tile;
            tile.Picture=new Image {Width=90,Height=106,Stretch=Stretch.Uniform};
            RenderOptions.SetBitmapScalingMode(tile.Picture,BitmapScalingMode.HighQuality);
            tile.Caption=new TextBlock{HorizontalAlignment=HorizontalAlignment.Center,
                FontWeight=FontWeights.SemiBold,FontSize=12,Margin=new Thickness(0,5,0,0)};
            var stack=new StackPanel();
            stack.Children.Add(tile.Picture);
            stack.Children.Add(tile.Caption);
            tile.Button=new Button {Height=TileHeight-8,Margin=new Thickness(6,4,6,4),
                Padding=new Thickness(1), Content=stack};
            tile.Button.Click+=(s,e)=>Go(target);
            panel.Children.Add(tile.Button);
            UpdateTile(i);
        }
        Get<ScrollViewer>("PageScroll").ScrollToHome();
    }
    void UpdateTile(int i) {
        var tile=tiles[i];
        bool warn=Attention(i), done=review[i].Reviewed;
        tile.Button.BorderBrush=index==i?SelectedEdge:Brushes.Transparent;
        tile.Button.Background=index==i?Pale:warn?Brushes.OldLace:Brushes.Transparent;
        tile.Caption.Foreground=warn?Amber:(done||index==i?Jade:Ink);
        tile.Caption.Text=(done?"✓  ":warn?"⚠  ":"")+(i+1);
        tile.Button.ToolTip="Страница "+(i+1)+"   ·   Масок: "+pages[i].boxes.Count+
            (warn?"\n"+Warning(i):done?"\nПроверена":"");
        if(tile.Angle!=pages[i].angle) {
            tile.Angle=pages[i].angle;
            tile.Raw=null;
            tile.Picture.Source=null;
            tile.Failed=false;
        }
        if(tile.Raw==null)return;
        var pic=tile.Raw;
        var group=new DrawingGroup();
        using(var dc=group.Open()) {
            dc.DrawImage(pic,new Rect(0,0,pic.PixelWidth,pic.PixelHeight));
            foreach(var b in pages[i].boxes)
                dc.DrawRectangle(Brushes.Black,null,new Rect(
                    b[0]*pic.PixelWidth,b[1]*pic.PixelHeight,
                    (b[2]-b[0])*pic.PixelWidth,(b[3]-b[1])*pic.PixelHeight));
        }
        group.Freeze();
        tile.Picture.Source=new DrawingImage(group);
    }
    void QueueThumbs() {
        if(!closed && tiles!=null && !busy && thumbWork.IsCompleted && !thumbTimer.IsEnabled)thumbTimer.Start();
    }
    void LoadVisible() {
        thumbTimer.Stop();
        if(tiles==null || busy || !thumbWork.IsCompleted)return;
        var scroll=Get<ScrollViewer>("PageScroll");
        int first=Math.Max(0,(int)(scroll.VerticalOffset/TileHeight)-1);
        int last=Math.Min(tiles.Length,first+3+(int)Math.Ceiling(scroll.ViewportHeight/TileHeight));
        for(int i=0;i<tiles.Length;i++) {
            if(i<first || i>=last) {
                tiles[i].Picture.Source=null;
                tiles[i].Raw=null;
            }
        }
        for(int i=first;i<last;i++) {
            if(tiles[i].Raw==null && !tiles[i].Failed) {
                thumbWork=ReadThumbnail(i);
                return;
            }
        }
    }
    async Task ReadThumbnail(int i) {
        var tile=tiles[i];
        try {
            var result=await engine.Ask(new{op="view",index=i,angle=pages[i].angle,thumbnail=true});
            tile.Raw=Decode(result.image);
            UpdateTile(i);
        } catch(Exception) {
            tile.Failed=true;
            tile.Button.ToolTip="Не удалось загрузить миниатюру. Откройте страницу для проверки.";
        } finally {
            if(!closed && !busy && !win.Dispatcher.HasShutdownStarted)thumbTimer.Start();
        }
    }
    static BitmapImage Decode(string encoded) {
        var pic=new BitmapImage();
        using(var stream=new System.IO.MemoryStream(Convert.FromBase64String(encoded))) {
            pic.BeginInit();
            pic.CacheOption=BitmapCacheOption.OnLoad;
            pic.StreamSource=stream;
            pic.EndInit();
            pic.Freeze();
        }
        return pic;
    }
    void ShowTile(int i) {
        var scroll=Get<ScrollViewer>("PageScroll");
        double top=i*TileHeight;
        if(top<scroll.VerticalOffset)scroll.ScrollToVerticalOffset(top);
        else if(top+TileHeight>scroll.VerticalOffset+scroll.ViewportHeight)
            scroll.ScrollToVerticalOffset(top+TileHeight-scroll.ViewportHeight);
        QueueThumbs();
    }
}
