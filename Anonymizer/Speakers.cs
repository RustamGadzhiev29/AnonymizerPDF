using System;
using System.Linq;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Controls;

partial class Desktop {
    // The worker recognizes only these non-personal role labels as metadata.
    static readonly string[] Roles={"Без роли","Судья","Секретарь","Истец","Ответчик","Представитель",
        "Прокурор","Адвокат","Свидетель","Эксперт","Потерпевший","Подсудимый","Заявитель","Третье лицо","Переводчик"};
    static readonly Regex SpeakerLabel=new Regex(
        @"(?m)^[ \t]*\[(\d{2,3}):(\d\d):(\d\d)\][ \t]+\[Участник ([1-9]\d*)(?: · ("+
        String.Join("|",Roles.Skip(1))+@"))?\]");
    ComboBox SpeakerCount {get{return Get<ComboBox>("SpeakerCount");}}
    StackPanel SpeakerRows {get{return Get<StackPanel>("SpeakerRows");}}

    void WireSpeakers() {
        SpeakerCount.Items.Add("Авто");
        for(int i=1;i<=12;i++)SpeakerCount.Items.Add(i.ToString());
        SpeakerCount.SelectedIndex=0;
        var enabled=Get<CheckBox>("Diarize");
        enabled.Checked+=(s,e)=>SpeakerCount.IsEnabled=true;
        enabled.Unchecked+=(s,e)=>SpeakerCount.IsEnabled=false;
        Get<Expander>("SpeakerRoles").Expanded+=(s,e)=>BuildSpeakerRows();
    }
    void ShowSpeakers(string warning) {
        Get<Expander>("SpeakerRoles").IsExpanded=false;
        SpeakerRows.Children.Clear();
        int count=SpeakerLabel.Matches(Draft.Text).Cast<Match>().Select(m=>m.Groups[4].Value).Distinct().Count();
        bool failed=!String.IsNullOrEmpty(warning);
        var note=Label("SpeakerNote");
        note.Text=failed?warning:(count>0?"Групп голосов — "+count+". Проверьте номера и назначьте роли вручную.":
            "Не удалось уверенно различить голоса. Проверьте метки в тексте.");
        note.Foreground=failed?Amber:System.Windows.Media.Brushes.SlateGray;
        Visible("SpeakerNote",failed || count>0 || Draft.Text.Contains("[Участник ?]") || Draft.Text.Contains("[Говорят одновременно]"));
        Visible("SpeakerRoles",count>0);
    }
    void BuildSpeakerRows() {
        SpeakerRows.Children.Clear();
        foreach(var group in SpeakerLabel.Matches(Draft.Text).Cast<Match>().GroupBy(m=>m.Groups[4].Value)) {
            string id=group.Key;
            var row=new DockPanel {Margin=new Thickness(0,2,0,2)};
            var play=new Button {Content="▶  Участник "+id,Style=(Style)win.Resources["Tool"],FontSize=12,
                Padding=new Thickness(5,5,5,5),Margin=new Thickness(0,0,6,0),ToolTip="Прослушать следующую реплику этой группы"};
            play.Click+=(s,e)=>PlaySpeaker(id);
            var roles=new ComboBox {ItemsSource=Roles,FontSize=12,MinHeight=26,VerticalContentAlignment=VerticalAlignment.Center};
            var current=group.Select(m=>m.Groups[5].Value).Distinct().ToArray();
            roles.SelectedIndex=current.Length==1?Math.Max(0,Array.IndexOf(Roles,current[0])):-1;
            roles.SelectionChanged+=(s,e)=>{
                if(roles.SelectedIndex>=0 && !busy && !cleanMode)AssignRole(id,roles.SelectedIndex);
            };
            row.Children.Add(play);
            row.Children.Add(roles);
            SpeakerRows.Children.Add(row);
        }
    }
    void PlaySpeaker(string id) {
        if(busy || cleanMode || !audioMode)return;
        var matches=SpeakerLabel.Matches(Draft.Text).Cast<Match>().Where(m=>m.Groups[4].Value==id).ToArray();
        if(matches.Length==0)return;
        int next=Draft.SelectionStart+Draft.SelectionLength;
        var match=matches.FirstOrDefault(m=>m.Index>=next)??matches[0];
        Draft.Focus();
        Draft.Select(match.Index,match.Length);
        int line=Draft.GetLineIndexFromCharacterIndex(match.Index);
        if(line>=0)Draft.ScrollToLine(line);
        SeekTo(Seconds(match));
        PlayAudio();
    }
    void AssignRole(string id,int role) {
        // Edit only known labels, leaving surrounding speech and manual fixes intact.
        string text=SpeakerLabel.Replace(Draft.Text,m=>{
            if(m.Groups[4].Value!=id)return m.Value;
            return m.Value.Substring(0,m.Groups[4].Index-m.Index)+id+(role==0?"":" · "+Roles[role])+"]";
        });
        if(text==Draft.Text)return;
        int caret=Draft.CaretIndex;
        Draft.SelectAll();
        Draft.SelectedText=text;
        Draft.Select(Math.Min(caret,text.Length),0);
    }
}
