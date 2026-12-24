using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

public class PageInfo {
    public int angle { get; set; }
    public List<double[]> boxes { get; set; }
    public string[] kinds { get; set; }
    public string note { get; set; }
    public PageInfo() { boxes=new List<double[]>(); note=""; }
}
public class AudioAlert {
    public double start, end;
    public string label, suggestion;
}
public class CopyCandidate {
    public int offset, length;
    public string tag;
}
public class Result {
    public string model;
    public string speakerWarning;
    public string text;
    public int missed;
    public double duration;
    public AudioAlert[] alerts;
    public CopyCandidate[] candidates;
    public string kind, message, image;
    public int count, done, total, dpi;
    public long size;
    public PageInfo[] pages;
}
class LocalEngine : IDisposable {
    public static Stream Resource(string name) {
        return Assembly.GetExecutingAssembly().GetManifestResourceStream(name);
    }
    readonly JavaScriptSerializer json = new JavaScriptSerializer {MaxJsonLength=128*1024*1024};
    Process process;
    static readonly UTF8Encoding Utf8 = new UTF8Encoding(false);
    public Action<Result> Progress;
    public bool Alive { get {return process!=null && !process.HasExited;} }
    public async Task Start(bool speech=false) {
        if (Alive) return;
        var dir = Path.GetDirectoryName(typeof(LocalEngine).Assembly.Location);
        var home = Path.Combine(dir,"runtime");
        if (!Directory.Exists(home) && !File.Exists(Path.Combine(dir,"packages.txt")))
            home=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"pii-local");
        if(speech) home=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"AnonymizerPDF-Audio");
        var py=Path.Combine(home,"python","python.exe");
        if(!File.Exists(py)) py=Path.Combine(home,".venv","Scripts","python.exe");
        if(speech && !File.Exists(py)) throw new Exception("Аудиомодуль не установлен. Выполните Anonymizer\\audio\\Install.ps1 для этого пользователя.");
        if(!File.Exists(py)) throw new Exception("Не найден локальный Python. Повторите установку программы или проверьте среду разработки pii-local.");
        using (var code = new MemoryStream()) {
            foreach(string name in speech ? new[]{"speech.py","speakers.py","desktop_speech.py"} : new[]{"core.py","redaction.py","worker.py"}) {
                using(var stream=Resource(name)) stream.CopyTo(code);
                code.WriteByte(10);
            }
            string args="-I -B -u -X utf8 -c \"import sys;engine_source=sys.stdin.buffer.read("+code.Length+");exec(compile(engine_source,'engine','exec'))\" \""+home+"\"";
            var psi = new ProcessStartInfo(py,args) { UseShellExecute=false, RedirectStandardInput=true,
                RedirectStandardOutput=true, RedirectStandardError=true, CreateNoWindow=true,
                WorkingDirectory=home, StandardOutputEncoding=Utf8, StandardErrorEncoding=Utf8 };
            psi.EnvironmentVariables["HF_HUB_OFFLINE"]="1";
            psi.EnvironmentVariables["TRANSFORMERS_OFFLINE"]="1";
            process = Process.Start(psi);
            process.ErrorDataReceived+=(s,e)=>{};
            process.BeginErrorReadLine();
            await process.StandardInput.BaseStream.WriteAsync(code.GetBuffer(),0,(int)code.Length);
        }
    }
    public async Task Send(object body) {
        if(!Alive)throw new Exception("Обработчик остановлен. Откройте документ заново.");
        byte[] bytes=Utf8.GetBytes(json.Serialize(body)+"\n");
        await process.StandardInput.BaseStream.WriteAsync(bytes,0,bytes.Length);
        await process.StandardInput.BaseStream.FlushAsync();
    }
    public async Task<Result> Ask(object body) {
        await Send(body);
        while(true) {
            string line=await process.StandardOutput.ReadLineAsync().ConfigureAwait(false);
            if(line==null)throw new Exception("Обработчик остановлен. Проверьте локальную среду и откройте файл заново.");
            if(!line.StartsWith("APP ")) continue;
            Result result=json.Deserialize<Result>(line.Substring(4));
            if(result.kind=="progress") {if(Progress!=null) Progress(result);continue;}
            if(result.kind=="error")throw new Exception(result.message);
            return result;
        }
    }
    public void Stop() {
        try { if(Alive) process.Kill(); } catch(InvalidOperationException) {}
    }
    public void Dispose() {
        if(process==null)return;
        try {process.StandardInput.Close();} catch {}
        process.Dispose();
    }
}
