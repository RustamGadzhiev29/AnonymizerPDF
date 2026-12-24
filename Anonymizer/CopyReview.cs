using System;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

partial class Desktop {
    const string MaskLabel="[СКРЫТО]";
    StackPanel Candidates {get{return Get<StackPanel>("CopyCandidates");}}
    bool ReviewEnabled {
        get {return cleanMode && hasCopy && !stale && AudioTypes().Any(t=>t=="PERSON" || t=="LOCATION");}
    }
    void UpdateCopyPanel() {
        bool enabled=ReviewEnabled;
        Label("AudioPanelTitle").Text=cleanMode?"Проверка копии":"Обезличивание";
        Visible("AudioSettingsHelp",!cleanMode);
        Visible("CopyPanel",enabled);
        Get<StackPanel>("CopyPanel").IsEnabled=!busy;
        Btn("RescanCopy").IsEnabled=enabled && !busy && !String.IsNullOrWhiteSpace(Clean.Text);
    }
    void ReviewSummary(string title,string help,bool attention) {
        Label("CopySummary").Text=title;
        Label("CopySummary").Foreground=attention?Amber:Jade;
        Label("CopyHelp").Text=help;
    }
    void InvalidateCandidates() {
        Candidates.Children.Clear();
        ReviewSummary("Копия изменена","Проверьте копию ещё раз. Ручные правки сохранятся.",true);
    }
    void ShowCandidateCount(bool resolved) {
        int count=Candidates.Children.Count;
        if(count>0)
            ReviewSummary("Подсказки  ·  "+count,
                textMode?"Нажмите «К тексту», чтобы проверить фрагмент.":"Нажмите на время, чтобы выделить фрагмент и прослушать запись.",true);
        else
            ReviewSummary(resolved?"Все подсказки разобраны":"У spaCy нет подсказок",
                "Проверьте текст вручную перед сохранением.",false);
    }
    async Task<bool> CheckCopy(LocalEngine job) {
        Get<CheckBox>("AudioChecked").IsChecked=false;
        Get<Expander>("AudioOptions").IsExpanded=false;
        Get<ScrollViewer>("AudioSidebar").ScrollToTop();
        Candidates.Children.Clear();
        ReviewSummary("Идёт проверка spaCy","Поиск возможных пропусков в копии…",false);
        try {
            var response=await job.Ask(new {op="review_text",text=Clean.Text,types=AudioTypes()});
            if(!cancelled)SetCandidates(response.candidates);
            return !cancelled;
        } catch(Exception ex) {
            // This second pass is advisory. Keep the primary result and all manual edits.
            Candidates.Children.Clear();
            ReviewSummary("Проверка spaCy не выполнена",ex.Message+" Проверьте копию вручную.",true);
            return false;
        } finally {
            if(cancelled)ReviewSummary("Проверка spaCy остановлена","Копия сохранена в окне. Можно повторить проверку.",true);
        }
    }
    void HideSelection() {
        if(busy || !cleanMode || Clean.SelectionLength==0)return;
        foreach(Border card in Candidates.Children) {
            var item=(CopyCandidate)card.Tag;
            if(item.offset==Clean.SelectionStart && item.length==Clean.SelectionLength) {
                ResolveCandidate(card,true);
                return;
            }
        }
        Clean.SelectedText=MaskLabel;
    }
    void SetCandidates(CopyCandidate[] items) {
        Candidates.Children.Clear();
        string text=Clean.Text;
        var marks=Regex.Matches(text,@"(?m)^[ \t]*\[(\d{2,3}):([0-5]\d):([0-5]\d)\]");
        int next=0, seconds=-1, end=0;
        var template=(DataTemplate)win.Resources["CopyCandidateCard"];
        foreach(var item in items) {
            if(item.offset<end || item.length<=0 || item.offset>text.Length-item.length ||
               (item.tag!="PER" && item.tag!="LOC"))
                throw new InvalidOperationException("Не удалось сопоставить подсказки с копией.");
            end=item.offset+item.length;
            string fragment=text.Substring(item.offset,item.length);
            if(fragment.Contains("\n") || fragment.Contains("\r") || fragment.Contains(MaskLabel))
                throw new InvalidOperationException("Проверьте границы фрагмента.");
            while(!textMode && next<marks.Count && marks[next].Index<=item.offset)seconds=Seconds(marks[next++]);
            int time=seconds;
            var card=(Border)template.LoadContent();
            card.Tag=item;
            ((TextBlock)card.FindName("Kind")).Text=item.tag=="PER"?"Возможное имя":"Возможное место";
            ((TextBlock)card.FindName("Fragment")).Text=fragment;
            var jump=(Button)card.FindName("Jump");
            jump.Content=time<0?"К тексту":"▶  "+Clock(time);
            jump.ToolTip=time<0?"Выделить фрагмент без таймкода":"Выделить и слушать с начала реплики";
            jump.Click+=(s,e)=>{
                if(!SelectCandidate(card))return;
                PauseAudio();
                if(time>=0){SeekTo(time);PlayAudio();}
            };
            ((Button)card.FindName("Hide")).Click+=(s,e)=>ResolveCandidate(card,true);
            ((Button)card.FindName("Dismiss")).Click+=(s,e)=>ResolveCandidate(card,false);
            Candidates.Children.Add(card);
        }
        ShowCandidateCount(false);
    }
    bool SelectCandidate(Border card) {
        if(busy || !audioMode || !ReviewEnabled || !Candidates.Children.Contains(card))return false;
        var item=(CopyCandidate)card.Tag;
        Clean.Focus();
        Clean.Select(item.offset,item.length);
        if(Clean.SelectionStart!=item.offset || Clean.SelectedText!=((TextBlock)card.FindName("Fragment")).Text) {
            InvalidateCandidates();
            Get<CheckBox>("AudioChecked").IsChecked=false;
            return false;
        }
        int line=Clean.GetLineIndexFromCharacterIndex(item.offset);
        if(line>=0)Clean.ScrollToLine(line);
        return true;
    }
    void ResolveCandidate(Border card,bool hide) {
        if(!SelectCandidate(card))return;
        PauseAudio();
        Get<CheckBox>("AudioChecked").IsChecked=false;
        var target=(CopyCandidate)card.Tag;
        if(hide) {
            // This edit has known bounds. All other edits discard the old offsets.
            switching=true;
            try {Clean.SelectedText=MaskLabel;}
            finally {switching=false;}
            audioDirty=true;
            foreach(Border other in Candidates.Children) {
                var item=(CopyCandidate)other.Tag;
                if(item.offset>target.offset)item.offset+=MaskLabel.Length-target.length;
            }
        }
        Candidates.Children.Remove(card);
        ShowCandidateCount(true);
        Status(hide?"Фрагмент скрыт в копии.":"Подсказка отклонена. Текст оставлен в копии.");
        UpdateAudio();
    }
}
