using System;
using System.IO;
using System.Reflection;
public class Verify {
    public static void Main(string[] args) {
        var asm=Assembly.LoadFrom(Path.GetFullPath(args[0]));
        var root=Path.GetFullPath(args[1]);
        var fn=asm.GetType("Setup").GetMethod("Extract");
        Action<int> update=i=>{if(i%20==0)Console.WriteLine(i+"%");};
        fn.Invoke(null,new object[]{root,update});
        if(!File.Exists(Path.Combine(root,"AnonymizerPDF.exe")))throw new Exception("app missing");
        Console.WriteLine("Done");
    }
}
