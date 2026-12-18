using System;
using System.IO;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using System.Threading.Tasks;
partial class Desktop {
    void Shot(string name,int w=1130,int h=744) {
        var layout=Get<System.Windows.Controls.Grid>("Layout");
        layout.Measure(new Size(w,h));
        layout.Arrange(new Rect(0,0,w,h));
        layout.UpdateLayout();
        var bmp=new RenderTargetBitmap(w,h,96,96,PixelFormats.Pbgra32);
        bmp.Render(layout);
        var enc=new PngBitmapEncoder();
        enc.Frames.Add(BitmapFrame.Create(bmp));
        using(var fs=File.Create(name+".png"))enc.Save(fs);
    }
    async Task Check(string input) {
        Shot("start");
        Shot("small",910,581);
        if(input=="")return;
        await OpenFile(input);
        Shot("view");
        await Scan();
        Console.WriteLine("Automatic: "+Total);
        if(Total==0)throw new Exception("No regions");
        Shot("scan");
        int initial=Total;
        Begin(new Point(paper.Width*.05,paper.Height*.8));
        End(new Point(paper.Width*.6,paper.Height*.88));
        if(Total!=initial+1)throw new Exception("manual");
        Undo();
        if(Total!=initial)throw new Exception("undo");
        for(int i=0;i<4;i++) await Rotate();
        if(Current.angle!=0)throw new Exception("rotation");
        Get<System.Windows.Controls.CheckBox>("Cap").IsChecked=true;
        await Save(Path.GetFullPath("portable_saved.pdf"));
        Shot("ready");
        Console.WriteLine(Label("Status").Text);
    }
    [STAThread] static int Main(string[] args) {
        try {
            var app=new Application();
            var desktop=new Desktop();
            var frame = new DispatcherFrame();
            Exception fault=null;
            Dispatcher.CurrentDispatcher.InvokeAsync(async ()=>{
                try{await desktop.Check(args.Length>0?Path.GetFullPath(args[0]):"");}
                catch(Exception e){fault=e;}
                finally{desktop.engine.Dispose();frame.Continue=false;}
            });
            Dispatcher.PushFrame(frame);
            if(fault!=null)throw fault;
            return 0;
        } catch(Exception e){Console.WriteLine(e);return 1;}
    }
}
