/* 以 OpenStreetMap API 更新一次性向量圖資快照。 */
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import {resolve,join} from 'node:path';

const directory=resolve(process.argv[2] || 'map-sources');
const selection=new Set(process.argv.slice(3));
const overpass='https://maps.mail.ru/osm/tools/overpass/api/interpreter';
const region='38.09,140.40,38.49,141.17';
const inner='38.19,140.74,38.38,141.03';
const selectors = [
  ['overview', `(way[highway~"^(motorway|trunk|primary|secondary)$"](${region});way[railway~"^(rail|tram)$"](${region});way[waterway~"^(river|canal)$"](${region});way[natural=coastline](38.03,140.88,38.53,141.18);)`],
  ['surface', `(way[natural=water](${region});rel[type=multipolygon][natural=water](${region});way[leisure~"^(park|garden|nature_reserve|golf_course)$"](${region});rel[type=multipolygon][leisure~"^(park|garden|nature_reserve)$"](${region});way[landuse=forest](${region});way[natural=wood](${region});)`],
  ['local-roads', `(way[highway~"^(tertiary|pedestrian|cycleway)$"](${region});way[highway=unclassified](${inner});)`]
];

// 中央商業區建物較密集，外區則以代表景點和區域中心作細部快照。
const areas={
 'aoba-castle':[140.842,38.244,140.865,38.266],
 'downtown':[140.859,38.254,140.889,38.280],
 'osaki':[140.832,38.263,140.857,38.282],
 'downtown-north':[140.858,38.275,140.886,38.296],
 'miyagino':[140.883,38.248,140.911,38.273],
 'aquarium':[140.969,38.263,141.005,38.295],
 'yakushido':[140.893,38.235,140.918,38.259],
 'arai':[140.941,38.229,140.966,38.252],
 'arahama':[140.974,38.210,141.018,38.244],
 'yagiyama':[140.832,38.228,140.857,38.251],
 'nagamachi':[140.867,38.210,140.891,38.233],
 'rairaikyo':[140.705,38.212,140.742,38.242],
 'akiu-falls':[140.596,38.259,140.629,38.291],
 'izumi-central':[140.865,38.311,140.892,38.338],
 'izumi-west':[140.817,38.317,140.845,38.342],
 'izumigatake':[140.700,38.390,140.748,38.428],
 'sakunami':[140.580,38.315,140.650,38.364]
};

async function save(file,url,valid,cap=24_000_000) {
  const target=join(directory,file);
  const exists=await readFile(target).catch(error=>{if(error.code!=='ENOENT')throw error;return null;});
  if(exists&&valid(exists)){ console.log('沿用快照 '+file); return; }
  const response=await fetch(url,{
    signal:AbortSignal.timeout(42000),redirect:'error',
    headers:{'User-Agent':'SendaiCityExplorer/1.0 (one-time static tourism map snapshot)'}
  });
  if(!response.ok) throw Object.assign(Error(file+'：HTTP '+response.status),{status:response.status});
  const reader=response.body.getReader();
  const chunks=[];
  let total=0;
  for(;;) {
    const {done,value}=await reader.read();
    if(done) break;
    total+=value.byteLength;
    if(total>cap) { await reader.cancel(); throw Error(file+'：圖資超過上限'); }
    chunks.push(value);
  }
  const bytes=Buffer.concat(chunks);
  if(!valid(bytes)) throw Error(file+'：資料格式不符或查詢超時');
  await writeFile(target,bytes);
  console.log(file+' '+total.toLocaleString()+' B');
}
const json=bytes=>{ try {const data=JSON.parse(bytes);return !data.remark&&Array.isArray(data.elements)&&data.elements.length>0;} catch {return false;} };
const xml=bytes=>bytes.toString('utf8',0,70).startsWith('<?xml')&&bytes.toString('utf8',Math.max(0,bytes.length-120)).includes('</osm>');
const selected=name=>!selection.size||selection.has(name);
await mkdir(directory,{recursive:true});

// 廣域查詢逐一執行，區域圖資另走 OSM 地圖介面，減少公共服務壓力。
const overviewTask=(async()=> {
  for(const [id,query] of selectors) {
    if(!selected(id))continue;
    try { await save(id+'.json',overpass+'?data='+encodeURIComponent('[out:json][timeout:31];'+query+';out geom;'),json); }
    catch(error) {console.error(error.message);process.exitCode=1;}
  }
})();
const pending=Object.entries(areas).filter(([id])=>selected(id)||selection.has('xml'));
async function saveArea(id,box,depth=0) {
  const [w,s,e,n]=box;
  try { await save(id+'.osm','https://www.openstreetmap.org/api/0.6/map?bbox='+box.join(','),xml); }
  catch(error) {
    // OSM API 不傳回超過 5 萬節點的街區，這時把同一方框拆成四塊。
    if(error.status!==400||depth>=2) throw error;
    const x=Number(((w+e)/2).toFixed(6)),y=Number(((s+n)/2).toFixed(6));
    const quadrants=[[w,s,x,y],[x,s,e,y],[w,y,x,n],[x,y,e,n]];
    for(const [index,quadrant] of quadrants.entries()) await saveArea(id+'-'+index,quadrant,depth+1);
  }
}
const areaTasks=Array.from({length:Math.min(pending.length,3)},async()=>{
  while(pending.length) {
    const [id,box]=pending.shift();
    try { await saveArea(id,box); }
    catch(error) {console.error(error.message);process.exitCode=1;}
  }
});
await Promise.all([overviewTask,...areaTasks]);
