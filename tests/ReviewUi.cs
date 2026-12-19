// Offline WPF integration test. Uses only the synthetic fixture passed by the test runner.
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
    static void Assert(bool pass,string message) {
        if(!pass)throw new Exception(message);
    }
    void Capture(string name,int w=1264,int h=790) {
        var layout=Get<Grid>("Layout");
        layout.Measure(new Size(w,h));
        layout.Arrange(new Rect(0,0,w,h));
        layout.UpdateLayout();
        var bmp=new RenderTargetBitmap(w,h,96,96,PixelFormats.Pbgra32);
        bmp.Render(layout);
        var encoder=new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(bmp));
        using(var stream=File.Create(name+".png"))encoder.Save(stream);
    }
    async Task Settle() {
        for(int i=0;busy && i<500;i++)await Task.Delay(20);
        await Dispatcher.Yield(DispatcherPriority.Background);
        Assert(!busy,"Timed out navigating pages");
    }
    async Task WaitForPreviews() {
        for(int i=0;i<200 && tiles.Any(t=>t.Raw==null);i++)await Task.Delay(25);
        Assert(tiles.All(t=>t.Raw!=null && t.Picture.Source!=null),"Thumbnails not ready");
    }
    static void TurningManualMask() {
        var state=new ReviewPage();
        var p=new PageInfo();
        state.Change(p,null,new[]{.1,.2,.4,.5});
        var turned=new PageInfo {angle=90};
        state.Rescan(turned);
        var b=turned.boxes.Single();
        Assert(Math.Abs(b[0]-.5)<1e-6 && Math.Abs(b[1]-.1)<1e-6 && Math.Abs(b[2]-.8)<1e-6 && Math.Abs(b[3]-.4)<1e-6,"Manual mask during auto-rotation");
        var first=new PageInfo {angle=90,kinds=new[]{"PERSON"}};
        first.boxes.Add(new[]{.11,.22,.33,.44});
        state.Rescan(first);
        state.Change(first,first.boxes[0],null);
        var similar=new PageInfo {angle=90,kinds=new[]{"PERSON","PASSPORT"}};
        similar.boxes.Add(new[]{.12,.22,.33,.44});
        similar.boxes.Add(new[]{.11,.22,.33,.44});
        state.Rescan(similar);
        Assert(similar.boxes.Count==3,"Removed mask suppressed a new match");
    }
    async Task UiChecks(string path) {
        TurningManualMask();
        Capture("empty");
        Capture("narrow-empty",920,570);
        await OpenFile(path);
        Assert(pages!=null && pages.Length==2,Label("Status").Text);
        Capture("open");
        await WaitForPreviews();
        await Scan();
        Assert(Total>0 && entries.Any(r=>r.Title=="Паспорт") && entries.Any(r=>r.Title=="ФИО"),"Category list missing");
        await WaitForPreviews();
        Capture("scan");
        Capture("narrow",920,570);
        Capture("normal");
        int count=Total;
        int startingAngle=Current.angle;
        var next=entries.First(r=>r.Page==1);
        Matches.SelectedItem=next;
        await Settle();
        Assert(index==1 && selected!=null && Matches.SelectedItem==next,"Jump to another page");
        tiles[0].Button.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        await Settle();
        Assert(index==0 && selected==null,"Click first thumbnail");
        Btn("Reviewed").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        Assert(State.Reviewed,"Review mark");
        var row=entries.First(r=>r.Page==0);
        Matches.SelectedItem=row;
        Assert(selected!=null && zoom>1,"Jump did not select the mask");
        Capture("selected");
        var previous=selected;
        var hit=overlay.Children.OfType<System.Windows.Shapes.Rectangle>().First(r=>r.Tag==selected);
        var center=new Point((selected[0]+selected[2])*paper.Width/2,(selected[1]+selected[3])*paper.Height/2);
        Begin(center,hit);
        End(new Point(center.X+14,center.Y+3));
        Assert(State.Uncovered && !State.Reviewed && Attention(index),"Movement warning");
        Undo();
        Assert(Current.boxes.Contains(previous) && !State.Uncovered,"Undo movement");
        Matches.SelectedItem=entries.First(r=>r.Areas.Contains(previous));
        Assert(selected==previous,"Reselect after undo");
        var grip=overlay.Children.OfType<System.Windows.Shapes.Rectangle>().First(r=>r.Tag is int && (int)r.Tag==3);
        Point p=new Point(selected[2]*paper.Width,selected[3]*paper.Height);
        Begin(p, grip);
        End(new Point(p.X+8,p.Y+6));
        Assert(selected!=null && selected[2]>previous[2] && selected[3]>previous[3],"Resize failed");
        var adjusted=selected;
        selected=Current.boxes.First(b=>b!=adjusted);
        var deleted=selected;
        RemoveSelected();
        Assert(Total==count-1 && Attention(0),"Missing removal warning");
        Begin(new Point(.1*paper.Width,.60*paper.Height));
        End(new Point(.31*paper.Width,.63*paper.Height));
        Assert(Total==count,"Manual edit");
        var manual=selected;
        await Navigate(1);
        Assert(index==1 && !State.CanUndo,"History crossed pages");
        NextWarning();
        await Settle();
        Assert(index==0,"Warning navigation");
        Undo();
        Assert(Total==count-1,"Undo across pages");
        State.Change(Current,null,manual);
        await Run("Повторный поиск…", async ()=>{
            var res=await engine.Ask(new{op="scan",types=Types(),angles=new int?[]{null,null}});
            ApplyScan(res.pages);
            await Refresh();
        });
        Assert(Total==count && Current.boxes.Contains(manual) && Current.boxes.Contains(adjusted),"Rescan lost manual edits");
        Assert(!Current.boxes.Any(b=>b.SequenceEqual(deleted)),"Deleted mask restored");
        Assert(Attention(index),"Warning lost");
        Status("Проверьте ручные исправления на странице.");
        Update();
        Capture("manual");
        for(int k=0;k<4;k++)await Rotate();
        Assert(Current.angle==startingAngle && Current.boxes.Any(b=>Math.Abs(b[0]-.1)<1e-6 && Math.Abs(b[1]-.6)<1e-6),"Rotation");
        Get<CheckBox>("Cap").IsChecked=false;
        await Save(Path.GetFullPath("checked.pdf"));
        Assert(File.Exists("checked.pdf"),Label("Status").Text);
        Console.WriteLine("UI checks passed. "+Label("Count").Text);
    }
    [STAThread] static int Main(string[] args) {
        try {
            var app=new Application();
            var ui=new Desktop();
            var frame=new DispatcherFrame();
            Exception failure=null;
            Dispatcher.CurrentDispatcher.InvokeAsync(async ()=>{
                try {await ui.UiChecks(args[0]);}
                catch(Exception e){failure=e;}
                finally {ui.thumbTimer.Stop();ui.engine.Dispose();frame.Continue=false;}
            });
            Dispatcher.PushFrame(frame);
            if(failure!=null){Console.Error.WriteLine(failure);return 1;}
            return 0;
        } catch(Exception e) {Console.Error.WriteLine(e);return 1;}
    }
}
