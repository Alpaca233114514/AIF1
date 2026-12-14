import assert from 'node:assert/strict'
import {playbackBudget} from './fuhd.js'

const pixels=b=>Math.round(3840*b.ratio(3840,2160,2))
for(const hz of [60,90,120,144,165]){
  const b=playbackBudget()
  let count=0
  for(let i=0;i<hz*10;i++)if(b.due(i*1000/hz))count++
  assert.ok(Math.abs(count-300)<=1,hz+' Hz: '+count)
  assert.equal(pixels(b),1440)
}
const b=playbackBudget()
assert.equal(b.ratio(1280,720,1),1)
assert.equal(b.ratio(360,760,3),1.5)
for(let t=0;t<5100;t+=55)assert.ok(b.due(t))
assert.equal(pixels(b),960)
b.reset()
assert.ok(b.due(100))
assert.ok(!b.due(110))
assert.ok(b.due(5000))
for(let i=1;i<=60*22;i++)b.due(5000+i*1000/60)
assert.equal(pixels(b),1440)
const live=playbackBudget(60)
for(let i=0;i<120;i++)assert.ok(live.due(i*1000/60))
console.log('FUHD frame pacing, pixel bounds, recovery and live cadence passed')
