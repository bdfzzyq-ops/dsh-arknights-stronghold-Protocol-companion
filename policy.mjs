import {loadAttn, forward, TI, TF} from './.runtime/attn.mjs';
import {fileURLToPath} from 'node:url';
import {readFileSync} from 'node:fs';

const net = loadAttn(fileURLToPath(new URL('./.runtime/econ-v0.3.0',import.meta.url)));
function decide({ti,tf,ptr,cands}) {
  const n=ti.length/TI;
  if (!Number.isInteger(n)||n<1||n>512||tf.length!==TF*n||
      !ti.every(v=>Number.isInteger(v)&&v>=0&&v<=32767)||!tf.every(Number.isFinite)||
      !cands.length||cands.length>512||ptr.length!==cands.length||
      !ptr.every(p=>p.length===2&&p.every(i=>Number.isInteger(i)&&i>=-1&&i<n))||
      !cands.every(c=>c.dyn.length===net.dynW&&c.dyn.every(Number.isFinite)&&
        Number.isInteger(c.t)&&c.t>=0&&c.t<12&&c.act)) throw Error('Invalid AlphaArk tokens');
  const {logits,value}=forward(net,Int16Array.from(ti),Float32Array.from(tf),ptr,cands);
  if (!logits.every(Number.isFinite)||!Number.isFinite(value)) throw Error('Invalid policy output');
  const best=logits.indexOf(Math.max(...logits));
  return {act:cands[best].act,logits:[...logits],value};
}
const smoke=process.argv[2]==='--smoke';
const zeros=n=>Array(n).fill(0);
const input=smoke?{ti:zeros(TI),tf:zeros(TF),ptr:[[-1,-1],[-1,-1]],
  cands:[{t:0,act:{kind:'end'}},{t:1,act:{kind:'buy',idx:0}}].map(c=>({...c,dyn:zeros(net.dynW)}))}
  :JSON.parse(readFileSync(0,'utf8'));
console.log(JSON.stringify({synthetic:smoke,...decide(input)}));
