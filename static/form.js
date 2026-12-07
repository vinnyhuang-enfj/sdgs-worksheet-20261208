const form=document.getElementById('worksheet'),statusText=document.getElementById('status'),submitButton=document.getElementById('submit');
function fitAnswer(input){
 if(!input.offsetParent)return;
 input.style.height='auto';
 input.style.height=(input.scrollHeight+input.offsetHeight-input.clientHeight)+'px';
}
function fitAnswers(){form.querySelectorAll('textarea[data-grow]').forEach(fitAnswer);}
form.addEventListener('input',event=>{if(event.target.matches('textarea[data-grow]'))fitAnswer(event.target);});
window.addEventListener('resize',fitAnswers);
function togglePlant(){
 const planted=form.querySelector('[name=q3_3]:checked')?.value==='人種的';
 const wild=form.querySelector('[name=q3_3]:checked')?.value==='森林自己來的';
 document.getElementById('planted').hidden=!planted;document.getElementById('planted').disabled=!planted;
 document.getElementById('wild').hidden=!wild;
 const input=document.getElementById('wild-name');input.disabled=!wild;input.required=wild;
 fitAnswers();
}
form.addEventListener('change',event=>{if(event.target.name==='q3_3')togglePlant();});
togglePlant();
document.getElementById('clear').addEventListener('click',()=>{
 if(!confirm('清除目前填寫內容？已送出的紀錄會保留，直到您再次確認送出。'))return;
 for(const input of form.querySelectorAll('input,textarea')){if(['checkbox','radio'].includes(input.type))input.checked=false;else input.value='';}
 togglePlant();statusText.textContent='已清空畫面，請重新填寫。';
});
form.addEventListener('submit',async event=>{
 event.preventDefault();if(submitButton.disabled)return;
 const data=new FormData(form),answers={};
 for(let n=1;n<=8;n++)for(let j=1;j<=2;j++)answers[`q${n}_${j}`]=String(data.get(`q${n}_${j}`)||'').trim();
 for(const key of ['q3_3','q4_3','q7_3'])answers[key]=data.get(key);
 answers.q3_4=answers.q3_3==='人種的'?data.getAll('q3_plants'):String(data.get('q3_wild')||'').trim();
 answers.q6_3=data.getAll('q6_3');
 if((Array.isArray(answers.q3_4)&&!answers.q3_4.length)||!answers.q6_3.length){statusText.textContent='請在問題 3-4 與問題 6-3 至少選擇一個選項（森林自己來的請填植物名稱）。';return;}
 submitButton.disabled=true;statusText.textContent='正在儲存…';
 try{
  const response=await fetch('/api/responses',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({answers})});
  const result=await response.json();if(!response.ok)throw new Error(typeof result.detail==='string'?result.detail:'尚未送出，請檢查欄位後重試。');
  statusText.textContent=`✓ 學習單已儲存，時間：${result.updated_at}。謝謝您的觀察與分享！`;
 }catch(error){statusText.textContent=error.message||'連線暫時異常，請保留畫面後重試。';}
 finally{submitButton.disabled=false;}
});
