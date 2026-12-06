/* Source audio plays while the timeline runs. The picture follows the audio clock, so a slow
   picture never drifts away from the voices. Whether there is any sound is asked from the server (app/film_export.py). */
'use strict';
(()=>{
 const shot=window.poohShotMode,$=id=>document.getElementById(id);if(!shot||window.poohSound)return;
 const audio=new Audio();audio.preload='auto';let has=false,on=true,asked='',src='';try{on=localStorage.getItem('pooh-sound')!=='off';}catch{}
 const engine=()=>window.spatialSceneAnimation?.info?.()||{},origin=()=>engine().videoOrigin||0;
 const button=document.createElement('button');button.type='button';button.id='shot-sound';button.className='shot-look';button.textContent='原声';button.title='播放时带原视频的声音';button.hidden=true;$('shot-timeline').append(button);
 const show=()=>{button.hidden=!has;button.setAttribute('aria-pressed',String(on));};
 button.onclick=()=>{on=!on;try{localStorage.setItem('pooh-sound',on?'on':'off');}catch{}reset();show();};
 async function ask(){
  const path=engine().videoPath,key=state.project?[state.project.id,state.project.version,path].join('|'):'';if(key===asked)return;asked=key;has=false;reset();show();if(!path)return;
  try{const r=await api(`/api/projects/${state.project.id}/film-sound`);if(key!==asked)return;has=!!r.sound;if(has&&src!==assetURL(path)){src=assetURL(path);audio.src=src;}}catch{}show();
 }
 const usable=()=>has&&on&&shot.active()&&!shot.info().exporting;
 /* The time of the play by the sound, or null when there is none to follow. The sound is moved only when the time was moved
    by someone else (a jump on the timeline, a new start); otherwise the picture goes to wherever the sound is. While the
    sound gets going the picture waits; when it will not start at all, the picture goes on alone until the next pause. */
 let last=null,waited=0,seen=0,alone=false;
 function reset(){audio.pause();last=null;alone=false;}
 function clock(t,rate){
  if(!usable()||alone)return null;const want=origin()+t,now=performance.now(),gap=Math.min(100,now-seen);seen=now;   // a page that stood still has not waited
 
  if(!(audio.duration>0)||want<0||want>=audio.duration-.03){if(!audio.paused)audio.pause();last=null;return null;}
  if(audio.playbackRate!==rate)audio.playbackRate=rate;
  if(last===null||Math.abs(t-last)>1e-3){audio.currentTime=want;last=t;waited=0;if(audio.paused)audio.play().catch(e=>{if(e.name==='NotAllowedError')alone=true;});return t;}
  if(audio.seeking||audio.paused||audio.readyState<3){waited+=gap;if(waited<3000)return t;alone=true;audio.pause();return null;}
  if(audio.currentTime-want>1){audio.currentTime=want;return t;}   // the page stood still: the sound comes back to the picture
  waited=0;return last=Math.max(t,audio.currentTime-origin());
 }
 setInterval(()=>{if(state.project)ask();if(!audio.paused&&(!shot.info().playing||!usable()))reset();},120);
 window.poohSound={clock,stop:reset,has:()=>has,info:()=>({has,on,paused:audio.paused,time:audio.currentTime,rate:audio.playbackRate,duration:audio.duration})};
})();
