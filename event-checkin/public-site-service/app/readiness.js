const launch=document.querySelector('.session');const initial=[document.querySelector('#session-status').textContent,document.querySelector('#session-title').innerHTML,document.querySelector('#session-description').textContent,document.querySelector('#session-facts').textContent];const sessions=[initial,['PROPOSED THEMES · FEBRUARY','Know yourself.<br>Know your values.','Character, emotional maturity and personal readiness. Two suggested seminars; titles and facilitators need organizer approval.','Dates and times to be confirmed'],['PROPOSED THEMES · MARCH','Connection takes<br>practice.','Communication and working through disagreement. Two suggested seminars with space for practical scenarios.','Dates and times to be confirmed'],['PROPOSED THEMES · APRIL','Choose with clarity.<br>Build with care.','Compatibility and boundaries. Two proposed seminars; no matchmaking or public readiness rankings.','Dates and times to be confirmed'],['PROPOSED THEMES · MAY','Money. Family.<br>Real expectations.','Financial responsibility and navigating family expectations. Two proposed seminars informed by participant interests.','Dates and times to be confirmed'],['PROPOSED THEMES · JUNE','A home with<br>room to grow.','Parenting and bringing the learning together. Two proposed seminars to close the six month journey.','Dates and times to be confirmed']];sessions[0]=initial;document.querySelectorAll('[data-month]').forEach(b=>b.onclick=()=>{document.querySelectorAll('[data-month]').forEach(x=>x.setAttribute('aria-selected',x===b));const s=sessions[+b.dataset.month];['session-status','session-title','session-description','session-facts'].forEach((id,i)=>document.getElementById(id).innerHTML=s[i]);const c=document.querySelector('.session a');c.textContent=document.body.dataset.inviteOnly==='true'?'Find your invitation':+b.dataset.month?'Register for the January launch':'Register free for the launch'});
const prompts=["“What does a healthy marriage look like beyond the wedding day?”", "“How do I know I’m ready for marriage?”", "“What does emotional maturity look like in everyday life?”", "“What should I look for when considering a compatible partner?”", "“How do I balance what I want with what my family expects?”", "“What money conversations should happen before a commitment?”"];document.querySelectorAll('[data-topic]').forEach(b=>b.onclick=()=>{document.querySelectorAll('[data-topic]').forEach(x=>x.setAttribute('aria-pressed',x===b));document.querySelector('#topic-question').textContent=prompts[+b.dataset.topic]});

// Website section links stay real anchors; indicate the section being read.
const navigationHeader=document.querySelector('body.flyer>header');
if(navigationHeader){
 const sectionLinks=[...navigationHeader.querySelectorAll('nav a[href^="#"]')];
 const linkedSections=sectionLinks.map(link=>({link,section:document.getElementById(link.hash.slice(1))})).filter(item=>item.section);
 let selectedSection='',navigationFrame=false;
 function showCurrentSection(id){
  if(id===selectedSection)return;selectedSection=id;
  linkedSections.forEach(({link,section})=>{if(section.id===id)link.setAttribute('aria-current','location');else link.removeAttribute('aria-current')});
  const current=linkedSections.find(item=>item.section.id===id)?.link;
  if(current){const bounds=current.getBoundingClientRect(),bar=current.parentElement.getBoundingClientRect();if(bounds.left<bar.left||bounds.right>bar.right)current.parentElement.scrollBy({left:bounds.left-bar.left-(bar.width-bounds.width)/2,behavior:'auto'})}
 }
 function updateSectionNavigation(){
  const edge=navigationHeader.getBoundingClientRect().bottom+80;
  const current=linkedSections.filter(item=>item.section.getBoundingClientRect().top<=edge).at(-1);
  showCurrentSection(current?.section.id||'');
 }
 function sizeSectionNavigation(){document.documentElement.style.scrollPaddingTop=(navigationHeader.getBoundingClientRect().height+24)+'px';updateSectionNavigation()}
 sectionLinks.forEach(link=>link.addEventListener('click',()=>showCurrentSection(link.hash.slice(1))));
 window.addEventListener('scroll',()=>{if(!navigationFrame){navigationFrame=true;requestAnimationFrame(()=>{navigationFrame=false;updateSectionNavigation()})}},{passive:true});
 window.addEventListener('hashchange',()=>showCurrentSection(location.hash.slice(1)));
 window.addEventListener('resize',sizeSectionNavigation,{passive:true});
 if('ResizeObserver' in window)new ResizeObserver(sizeSectionNavigation).observe(navigationHeader);
 sizeSectionNavigation();
}
