import {$,all,pressed,save,rendererScript} from './ui.js'

export function connectCamera(stateView){
 const {web,canvas,camera,scene,render,stop,snapshot,collection,cancelRedraw}=stateView
 const dialog=$('#photo'),previewCanvas=$('#photo-image')
 const screen=previewCanvas.getContext('2d',{alpha:false})
 const cameraImage=document.createElement('canvas'),image=cameraImage.getContext('2d',{alpha:false})
 const run=$('#photo-run'),saveButton=$('#photo-save'),quick=$('#photo-quick')
 const progress=$('#photo-progress'),state=$('#photo-state'),clock=$('#photo-clock'),hint=$('#photo-hint')
 let edge=1920,samples=32,frame=null,job=null,outputName=''
 const ready=()=>typeof Worker!=='undefined'&&typeof OffscreenCanvas!=='undefined'&&!!web.getContext().getExtension('EXT_color_buffer_float')
 function controls(){
   const busy=!!job
   run.disabled=!ready()
   run.textContent=busy?'停止拍摄':'开始拍摄'
   run.dataset.busy=String(busy)
   $('#photo-settings').disabled=busy
   for(const option of all('[data-samples]'))option.disabled=run.disabled
   saveButton.disabled=!outputName
   quick.disabled=busy
 }
 function dimensions(){
   const ratio=frame.aspect
   const w=ratio>=1?edge:Math.max(1,Math.round(edge*ratio)),h=ratio>=1?Math.max(1,Math.round(w/frame.aspect)):edge
   $('#photo-size').textContent=w+' × '+h
   return {width:w,height:h}
 }
 // Resolve down to physical screen pixels before compositing. The browser's
 // one-step CSS minification can skip narrow reflection lines on a 4K frame.
 function showImage(){
   if(!frame||!dialog.open)return
   const {width:w,height:h}=previewCanvas.getBoundingClientRect()
   const scale=Math.min(1,devicePixelRatio*Math.min(w/cameraImage.width,h/cameraImage.height))
   const W=Math.max(1,Math.round(cameraImage.width*scale)),H=Math.max(1,Math.round(cameraImage.height*scale))
   if(previewCanvas.width!==W)previewCanvas.width=W
   if(previewCanvas.height!==H)previewCanvas.height=H
   screen.imageSmoothingQuality='high'
   screen.drawImage(cameraImage,0,0,W,H)
 }
 new ResizeObserver(showImage).observe(previewCanvas)
 function preview(){
   if(!frame)return
   const {width,height}=dimensions()
   cameraImage.width=width;cameraImage.height=height
   previewCanvas.style.aspectRatio=width+' / '+cameraImage.height
   image.imageSmoothingQuality='high'
   image.drawImage(frame.still,0,0,cameraImage.width,cameraImage.height)
   showImage()
   state.textContent='等待拍摄'
   clock.textContent='';progress.value=0
   outputName=''
   $('#photo-badge').textContent='取景'
   hint.textContent=!ready()?'当前浏览器仅支持保存预览。':
     edge===3840?'4K 照片耗时较长，建议先用 8 次采样查看效果。':'采样次数越多，画面噪点越少，拍摄时间越长。'
   controls()
 }
 for(const key of ['edge','samples']){
   const group=all('[data-'+key+']')
   for(const b of group)b.onclick=()=>{
     if(job||b.getAttribute('aria-pressed')==='true')return
     for(const item of group)pressed(item,item===b)
     if(key==='edge')edge=+b.dataset.edge
     else samples=+b.dataset.samples
     preview()
   }
 }
 const seconds=t=>{const sec=Math.floor(t/1000);return Math.floor(sec/60)+':'+String(sec%60).padStart(2,'0')}
 function finish(work){
   clearInterval(work.timer)
   if(work.worker)work.worker.terminate()
   if(work.url)URL.revokeObjectURL(work.url)
   if(job===work)job=null
   controls()
 }
 function stopJob(){
   if(!job)return
   finish(job)
   state.textContent='已停止'
   hint.textContent=outputName?'最后一张完整画面已保留，可以保存。':'可以更换设置后重新开始。'
 }
 function failJob(work,error){
   if(work!==job)return
   finish(work)
   state.textContent='拍摄中断'
   hint.textContent=edge>1920?'请尝试更小的尺寸，或直接保存车库截图。':'请重试，或直接保存车库截图。'
   console.warn('Photo renderer',error)
 }
 async function start(){
   if(job){stopJob();return}
   preview()
   const size=dimensions(),work={worker:null,begin:performance.now()}
   job=work
   controls()
   state.textContent='载入资源'
   progress.max=samples
   work.timer=setInterval(()=>{clock.textContent=seconds(performance.now()-work.begin)},250)
   hint.textContent=samples===8?'完成 8 次采样后即可保存。':'完成 8 次采样后即可保存首张照片，后续采样将继续。'
   try{
     const [script,bytes]=await Promise.all([rendererScript(),snapshot()])
     if(job!==work)return
     work.url=URL.createObjectURL(script)
     const worker=work.worker=new Worker(work.url)
     worker.onerror=e=>failJob(work,e.message)
     worker.onmessageerror=()=>failJob(work,'Unsupported worker response')
     worker.onmessage=({data})=>{
       if(job!==work){data.bitmap?.close();return}
       if(data.error){failJob(work,data.error);return}
       if(data.label)state.textContent=data.label
       if(data.progress!=null||data.sample){
         progress.value=data.sample??data.progress
         if(data.progress!=null)state.textContent='拍摄中 '+Math.min(99,Math.floor(100*data.progress/samples))+'%'
       }
       if(!data.bitmap)return
       const {x,y}=data.tile||{x:0,y:0}
       image.drawImage(data.bitmap,x,y)
       data.bitmap.close()
       showImage()
       if(data.tile){
         $('#photo-badge').textContent='拍摄中'
         return
       }
       const count=data.sample
       $('#photo-badge').textContent=count+' / '+samples+' 次采样'
       state.textContent='拍摄中 '+Math.floor(100*count/samples)+'%'
       outputName=frame.stem+'-'+size.width+'x'+size.height+'-'+count+'spp.png'
       saveButton.disabled=false
       hint.textContent='可先保存当前照片，后续采样将继续。'
       if(count===samples){
         state.textContent='已完成 '+count+' 次采样'
         clock.textContent=seconds(performance.now()-work.begin)
         hint.textContent='照片已生成，可保存为 PNG。'
         finish(work)
       }
     }
     const model=bytes.slice(0)
     worker.postMessage({model,goal:samples,...frame.camera,...size},[model])
   }catch(e){failJob(work,e)}
 }
 function take(){
   if($('dialog[open]')||$('#capture').disabled)return
   // A native dialog queues its close event. Finish the previous shot here
   // if it is reopened from the keyboard before the queued event fires.
   if(frame)clearShot()
   stop();cancelRedraw();render()
   const {cam,dark}=stateView
   const still=document.createElement('canvas')
   still.width=canvas.width;still.height=canvas.height
   still.getContext('2d',{alpha:false}).drawImage(canvas,0,0)
   frame={still,aspect:camera.aspect,stem:collection.stem()+'-'+cam+(dark?'-night':'-day'),
     camera:{position:camera.position.toArray(),orientation:camera.quaternion.toArray(),projection:camera.projectionMatrix.toArray(),
       light:{dark,rotation:scene.environmentRotation.toArray(),power:scene.environmentIntensity}}}
   $('#photo-car').textContent=[collection.label(),dark?'夜景':'日景'].join('　·　')
   dialog.showModal()
   preview()
 }
 function exportPNG(node,stem){
   node.toBlob(blob=>{if(blob)save(blob,stem)},'image/png')
 }
 saveButton.onclick=()=>{if(outputName)exportPNG(cameraImage,outputName)}
 quick.onclick=()=>{
   const {width,height}=dimensions()
   const name=frame.stem+'-preview-'+width+'x'+height+'.png'
   const still=frame.still
   if(still.width===width&&still.height===height)return exportPNG(still,name)
   // Keep supersampling for smaller exports. Larger shots need a fresh render
   // at the selected size with the projection captured on entering photo mode.
   if(still.width>=width&&still.height>=height){
     const copy=document.createElement('canvas')
     copy.width=width;copy.height=height
     const ctx=copy.getContext('2d',{alpha:false})
     ctx.imageSmoothingQuality='high'
     ctx.drawImage(still,0,0,width,height)
     return exportPNG(copy,name)
   }
   try{
     render(true,{width,height,aspect:frame.aspect,projection:frame.camera.projection})
     if(web.getContext().isContextLost()||canvas.width!==width||canvas.height!==height)throw Error('Screenshot size unavailable')
     exportPNG(canvas,name)
   }catch(error){
     hint.textContent='当前设备无法导出此尺寸，请尝试较小的尺寸。'
     console.warn('Garage screenshot',error)
   }finally{render()}
 }
 run.onclick=start
 function clearShot(){
   stopJob();frame=null;outputName=''
   cameraImage.width=1;cameraImage.height=1
   previewCanvas.width=1;previewCanvas.height=1
   render()
 }
 $('#photo-close').onclick=()=>dialog.close()
 dialog.addEventListener('close',()=>{if(!dialog.open&&frame)clearShot()})
 addEventListener('keydown',e=>{
   if(dialog.open){e.stopImmediatePropagation();return}
   if($('dialog[open]'))return
   if(e.code==='KeyP'&&!e.repeat&&!e.ctrlKey&&!e.altKey&&!e.metaKey){e.preventDefault();take()}
 },true)
 addEventListener('hashchange',()=>{if(dialog.open)dialog.close()})
 $('#capture').onclick=take
}
