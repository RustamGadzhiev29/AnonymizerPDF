using System;
using System.IO;
using System.IO.Packaging;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Xml;

partial class Desktop {
    // Text files and transcripts share the two-pane review and export workflow.
    bool textMode;
    string textPath;
    bool EditorOpen {get{return textMode ? textPath!=null : audioPath!=null;}}

    async Task OpenText(string path) {
        if(busy || !DiscardAudio())return;
        string text=null;
        await Run("Читаю текст…",async ()=>{
            path=LocalPath(path);
            text=await Task.Run(()=>ReadDocumentText(path));
        });
        if(text==null)return;
        ClosePlayer();
        audioPath=null;
        textMode=true;
        textPath=path;
        SetDraft(text,new AudioAlert[0]);
        SwitchMode(true);
        Status(MatchesFormat(path,"*.docx")?
            "Загружен основной текст Word. Проверьте содержимое и порядок строк таблиц перед обезличиванием.":
            "Выберите категории и нажмите «Обезличить текст». Оригинал останется без изменений.");
    }

    static string ReadDocumentText(string path) {
        bool word=MatchesFormat(path,"*.docx");
        using(var stream=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read)) {
            if(stream.Length>(word?64:8)*1024*1024)
                throw new IOException("Файл слишком большой. Разделите документ на части.");
            string text;
            if(word) {
                try {text=ReadWordBody(stream);}
                catch(Exception ex) {
                    if(!(ex is FileFormatException || ex is XmlException || ex is InvalidDataException))throw;
                    throw new IOException("Не удалось прочитать DOCX. Проверьте целостность файла и защиту паролем.",ex);
                }
            } else {
                var bytes=new BinaryReader(stream).ReadBytes((int)stream.Length);
                text=DecodeText(bytes);
            }
            if(text.Length>1000000)throw new IOException("В тексте больше миллиона символов. Разделите документ на части.");
            if(String.IsNullOrWhiteSpace(text))throw new IOException("Нет текста для обработки. Для скана откройте изображение или PDF.");
            if(text.Any(c=>char.IsControl(c) && c!='\r' && c!='\n' && c!='\t'))
                throw new IOException("Файл содержит двоичные данные. Сохраните его как текст UTF-8.");
            return text;
        }
    }

    static string DecodeText(byte[] bytes) {
        try {
            if(bytes.Length>=2 && ((bytes[0]==255 && bytes[1]==254) || (bytes[0]==254 && bytes[1]==255)))
                return new UnicodeEncoding(bytes[0]==254,true,true).GetString(bytes,2,bytes.Length-2);
            var utf8=new UTF8Encoding(false,true);
            if(bytes.Length>=3 && bytes[0]==239 && bytes[1]==187 && bytes[2]==191)
                return utf8.GetString(bytes,3,bytes.Length-3);
            try {return utf8.GetString(bytes);}
            catch(DecoderFallbackException) {return Encoding.GetEncoding(1251).GetString(bytes);}
        } catch(DecoderFallbackException) {
            throw new IOException("Не удалось прочитать кодировку. Сохраните текст в UTF-8.");
        }
    }

    static string ReadWordBody(Stream input) {
        // Never follow relationships or copy other parts from the input package.
        var uri=new Uri("/word/document.xml",UriKind.Relative);
        var settings=new XmlReaderSettings {DtdProcessing=DtdProcessing.Prohibit, XmlResolver=null,
            MaxCharactersInDocument=32*1024*1024};
        var output=new StringBuilder();
        using(var package=Package.Open(input,FileMode.Open,FileAccess.Read)) {
            if(!package.PartExists(uri))throw new FileFormatException();
            using(var stream=package.GetPart(uri).GetStream(FileMode.Open,FileAccess.Read))
            using(var reader=XmlReader.Create(stream,settings)) {
                reader.MoveToContent();
                string ns=reader.NamespaceURI;
                if(reader.LocalName!="document" || (ns!="http://schemas.openxmlformats.org/wordprocessingml/2006/main" &&
                    ns!="http://purl.oclc.org/ooxml/wordprocessingml/main"))throw new FileFormatException();
                if(!reader.ReadToDescendant("body",ns))throw new FileFormatException();
                int body=reader.Depth,skip=-1;
                while(reader.Read() && reader.Depth>body) {
                    if(skip>=0) {
                        if(reader.Depth==skip)skip=-1;
                        continue;
                    }
                    if(reader.NodeType!=XmlNodeType.Element)continue;
                    if(reader.LocalName=="AlternateContent" || (reader.NamespaceURI==ns &&
                        (reader.LocalName=="del" || reader.LocalName=="moveFrom" || reader.LocalName=="drawing" ||
                         reader.LocalName=="pict" || reader.LocalName=="object"))) {
                        if(!reader.IsEmptyElement)skip=reader.Depth;
                        continue;
                    }
                    if(reader.NamespaceURI!=ns)continue;
                    switch(reader.LocalName) {
                        case "p": output.Append('\n'); break;
                        case "t": output.Append(reader.ReadString()); break;
                        case "tab": output.Append('\t'); break;
                        case "cr": case "br": output.Append('\n'); break;
                    }
                }
            }
        }
        if(output.Length>0 && output[0]=='\n')output.Remove(0,1);
        return output.ToString();
    }
}
