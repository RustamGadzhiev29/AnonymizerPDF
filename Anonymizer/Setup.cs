using System;
using System.IO;
using System.IO.Compression;
using System.Drawing;
using System.Windows.Forms;
using System.Threading.Tasks;
using System.Reflection;

[assembly: AssemblyTitle("Установка — Анонимайзер PDF")]
[assembly: AssemblyVersion("0.1.0.0")]
class Setup : Form {
    const string FileName="AnonymizerPDF.exe";
    readonly string folder=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"AnonPDF-0.1");
    readonly Label info=new Label {AutoSize=false,Left=24,Top=85,Width=495,Height=100};
    readonly Button go=new Button {Left=335,Top=237,Width=180,Height=40,Text="Установить",FlatStyle=FlatStyle.Flat,BackColor=Color.FromArgb(0,121,110),ForeColor=Color.White};
    readonly ProgressBar bar=new ProgressBar {Left=24,Top=194,Height=10,Width=491};
    readonly CheckBox shortcut=new CheckBox {Left=24,Top=243,Text="Ярлык на рабочем столе",Width=285,Checked=true};
    bool running,done;
    public static void Extract(string target, Action<int> update) {
        string root=Path.GetFullPath(target);
        if(Directory.Exists(root) || File.Exists(root))throw new IOException("Папка уже существует. Установленные файлы не изменены.");
        string staging=root+"."+Guid.NewGuid().ToString("N").Substring(0,8);
        Directory.CreateDirectory(staging);
        string prefix=staging+Path.DirectorySeparatorChar;
        foreach(var name in new[]{"components","application"}) {
            using(var input=Assembly.GetExecutingAssembly().GetManifestResourceStream(name))
            using(var zip=new ZipArchive(input,ZipArchiveMode.Read)) {
                int n=0;
                foreach(var item in zip.Entries) {
                    var path=Path.GetFullPath(Path.Combine(staging,item.FullName));
                    if(!path.StartsWith(prefix,StringComparison.OrdinalIgnoreCase) || item.FullName.Contains(":"))
                        throw new InvalidDataException("Недопустимый путь в пакете.");
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    using(var src=item.Open())
                    using(var dest=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None)) {
                        src.CopyTo(dest,131072);
                        if(dest.Length!=item.Length)throw new InvalidDataException("Пакет повреждён.");
                    }
                    n++;
                    if(name=="components" && n%100==0)update((int)(n*98L/zip.Entries.Count));
                }
            }
        }
        Directory.Move(staging,root);
        update(100);
    }
    void Link() {
        string file=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),"Анонимайзер PDF.lnk");
        if(File.Exists(file))return;
        dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic link=shell.CreateShortcut(file);
        link.TargetPath=Path.Combine(folder,FileName);
        link.WorkingDirectory=folder;
        link.Save();
    }
    public Setup() {
        Font=new Font("Segoe UI",10);
        Text="Анонимайзер PDF";
        StartPosition=FormStartPosition.CenterScreen;
        MaximizeBox=false; FormBorderStyle=FormBorderStyle.FixedDialog;
        AutoScaleMode=AutoScaleMode.Dpi;
        BackColor=Color.White;
        ClientSize=new Size(540,300);
        var title=new Label{Text="Анонимайзер PDF    0.1",Font=new Font("Segoe UI",15,FontStyle.Bold),
            TextAlign=ContentAlignment.MiddleLeft,Padding=new Padding(18,0,0,0),Dock=DockStyle.Top,Height=64,
            ForeColor=Color.White,BackColor=Color.FromArgb(21,44,63)};
        info.Text="Установка для текущего пользователя. Нужно около 2,5 ГБ. Модель RuBERT и распознавание сканов входят в комплект.\r\n\r\n"+folder;
        Controls.AddRange(new Control[]{title,info,bar,shortcut,go});
        FormClosing+=(s,e)=>e.Cancel=running;
        go.Click+=async (s,e)=>{
            if(done) {Close(); return;}
            running=true;
            go.Enabled=shortcut.Enabled=false;
            info.Text="Распаковка компонентов на этом компьютере…";
            try{
                var progress=new Progress<int>(value=>bar.Value=value);
                await Task.Run(()=>Extract(folder,((IProgress<int>)progress).Report));
                info.Text="Установка завершена. Программа находится в папке\r\n"+folder+"\r\n\r\nЗапустите "+FileName+".";
                if(shortcut.Checked)try {Link();}catch{info.Text+=" Ярлык не создан.";}
            }catch(Exception ex){info.Text="Установка не выполнена. "+ex.GetBaseException().Message;}
            running=false;
            done=true;
            go.Enabled=true;
            go.Text="Закрыть";
        };
    }
    [STAThread] static void Main() {Application.EnableVisualStyles();Application.Run(new Setup());}
}
