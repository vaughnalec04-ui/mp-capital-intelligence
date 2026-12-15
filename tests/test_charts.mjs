// Dependency-free chart behavior checks. All observations below are synthetic.
// Run: node --test tests/test_charts.mjs
import assert from 'node:assert/strict';
import test from 'node:test';
import {workforceChart} from '../app/static/charts.js';

const observation=(week,hours=80,people=4)=>({week,hours,people});
const attributes=tag=>Object.fromEntries([...tag.matchAll(/([\w-]+)="([^"]*)"/g)].map(m=>[m[1],m[2]]));
function hourBars(html){
 return [...html.matchAll(/<rect\b([^>]*)><title>Week of ([^:]+):[^<]*<\/title><\/rect>/g)].map(m=>{
  const a=attributes(m[1]);
  return {week:m[2],x:Number(a.x)+Number(a.width)/2,height:Number(a.height)};
 });
}
const peopleLines=html=>[...html.matchAll(/<polyline\b[^>]*points="([^"]+)"[^>]*>/g)].map(m=>m[1].split(' ').map(p=>p.split(',').map(Number)));
const peopleDots=html=>[...html.matchAll(/<circle\b([^>]*)>/g)].map(m=>attributes(m[1]));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-8,`${a} is not close to ${b}`);

test('elapsed weeks determine spacing, and missing weeks add no invented bars',()=>{
 const html=workforceChart([
  observation('2025-01-06'),observation('2025-01-13'),observation('2025-01-27'),
 ]);
 const bars=hourBars(html);
 assert.equal(bars.length,3);
 assert.deepEqual(bars.map(b=>b.week),['2025-01-06','2025-01-13','2025-01-27']);
 near(bars[2].x-bars[1].x,2*(bars[1].x-bars[0].x));
 assert.match(html,/Blank weeks have no supplied observations/);
 assert.match(html,/>Jan 20<\/text>/);
});

test('people lines connect consecutive observations and stop at missing weeks',()=>{
 const html=workforceChart([
  observation('2025-01-06'),observation('2025-01-13'),
  observation('2025-01-27'),observation('2025-02-03'),
 ]);
 const bars=hourBars(html),lines=peopleLines(html);
 assert.equal(lines.length,2);
 assert.deepEqual(lines.map(line=>line.map(point=>point[0])),[
  [bars[0].x,bars[1].x],[bars[2].x,bars[3].x],
 ]);
 assert.equal(peopleDots(html).length,4);
});

test('isolated observations retain visible people markers without an invented connecting line',()=>{
 const html=workforceChart([observation('2025-01-06'),observation('2025-01-27')]);
 assert.equal(hourBars(html).length,2);
 assert.equal(peopleDots(html).length,2);
 assert.equal(peopleLines(html).length,0);
});

test('out-of-order observations render chronologically without changing caller data',()=>{
 const rows=Object.freeze([
  Object.freeze(observation('2025-01-27')),
  Object.freeze(observation('2025-01-06')),
  Object.freeze(observation('2025-01-13')),
 ]);
 const before=JSON.stringify(rows);
 assert.deepEqual(hourBars(workforceChart(rows)).map(b=>b.week),['2025-01-06','2025-01-13','2025-01-27']);
 assert.equal(JSON.stringify(rows),before);
});

test('consecutive calendar weeks spanning daylight saving time remain evenly spaced',()=>{
 const html=workforceChart([
  observation('2025-03-03'),observation('2025-03-10'),observation('2025-03-17'),
 ]);
 const bars=hourBars(html);
 near(bars[1].x-bars[0].x,bars[2].x-bars[1].x);
 assert.equal(peopleLines(html).length,1);
 assert.equal(peopleLines(html)[0].length,3);
 assert.doesNotMatch(html,/Blank weeks/);
});

test('a single observed week is drawable and an empty series stays explicitly empty',()=>{
 const one=workforceChart([observation('2025-01-06')]);
 assert.equal(hourBars(one).length,1);
 assert.equal(peopleDots(one).length,1);
 assert.doesNotMatch(one,/NaN|Infinity/);
 const empty=workforceChart([]);
 assert.doesNotMatch(empty,/<svg/);
 assert.match(empty,/No structured workforce records/);
});

test('invalid, duplicate or inconsistent week dates produce a data-quality message',()=>{
 for(const rows of [
  [observation('not-a-date')],
  [observation('2025-02-30')],
  [observation('2025-01-06'),observation('2025-01-06')],
  [observation('2025-01-06'),observation('2025-01-14')],
 ]){
  const html=workforceChart(rows);
  assert.doesNotMatch(html,/<svg/);
  assert.match(html,/weekly chart/i);
 }
});
