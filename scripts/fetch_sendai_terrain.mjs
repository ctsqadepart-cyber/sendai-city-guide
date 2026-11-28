/* 由免金鑰的 Mapzen Terrain Tiles 重新取樣仙台周圍的高程。 */
import {createRequire} from 'node:module';
import {readFile,mkdir,writeFile} from 'node:fs/promises';
import {dirname,join} from 'node:path';

const require=createRequire(import.meta.url);
const sharp=require(process.env.SENDAI_SHARP_MODULE || 'sharp');
const output=process.argv[2] || 'data/terrain.json';
const cache=process.argv[3] || join(dirname(output),'terrain-tiles');
const zoom=10, cells=2**zoom, width=257, height=209;
const bounds=[140.29,37.96,141.33,38.61];
const [west,south,east,north]=bounds;
const pixels=(lon,lat)=>{
  const sine=Math.sin(lat*Math.PI/180);
  return [(180+lon)/360*cells*256,(.5-Math.log((1+sine)/(1-sine))/(4*Math.PI))*cells*256];
};
const [left,top]=pixels(west,north), [right,bottom]=pixels(east,south);
await Promise.all([mkdir(cache,{recursive:true}),mkdir(dirname(output),{recursive:true})]);
const tasks=[];
for(let x=Math.floor(left/256);x<=Math.floor((right+1)/256);x++)
  for(let y=Math.floor(top/256);y<=Math.floor((bottom+1)/256);y++)tasks.push([x,y]);
const buffers=new Map();
await Promise.all(Array.from({length:3},async()=>{
  while(tasks.length){
    const [x,y]=tasks.shift();
    const file=join(cache,x+'-'+y+'.png');
    const bytes=await readFile(file).catch(async error=>{
      if(error.code!=='ENOENT')throw error;
      const response=await fetch(`https://s3.amazonaws.com/elevation-tiles-prod/terrarium/${zoom}/${x}/${y}.png`,{
        signal:AbortSignal.timeout(25000),redirect:'error',
        headers:{'User-Agent':'SendaiCityExplorer/1.0 (one-time static tourism terrain snapshot)'}
      });
      if(!response.ok)throw Error('標高圖磚 HTTP '+response.status);
      const result=Buffer.from(await response.arrayBuffer());
      if(result.byteLength>1_000_000)throw Error('標高圖磚超過大小上限');
      await writeFile(file,result);
      return result;
    });
    const decoded=await sharp(bytes).toColourspace('srgb').removeAlpha().raw().toBuffer({resolveWithObject:true});
    if(decoded.info.width!==256||decoded.info.height!==256||decoded.info.channels!==3)throw Error('高程圖磚規格不符');
    buffers.set(x+'/'+y,decoded.data);
  }
}));
function sample(x,y){
  const bytes=buffers.get(Math.floor(x/256)+'/'+Math.floor(y/256));
  const index=((y%256)*256+x%256)*3;
  return bytes[index]*256 + bytes[index+1] + bytes[index+2]/256 - 32768;
}
const elevations=[];
for(let row=0;row<height;row++){
  for(let col=0;col<width;col++){
    const [x,y]=pixels(west+(east-west)*col/(width-1),north-(north-south)*row/(height-1));
    const ix=Math.floor(x),iy=Math.floor(y);
    const fx=x-ix,fy=y-iy;
    const upper=sample(ix,iy)*(1-fx)+sample(ix+1,iy)*fx;
    const lower=sample(ix,iy+1)*(1-fx)+sample(ix+1,iy+1)*fx;
    elevations.push(Math.round(upper*(1-fy)+lower*fy));
  }
}
const relief={
  bounds,width,height,elevations,source:'https://registry.opendata.aws/terrain-tiles/',
  attribution:'Mapzen Terrain Tiles · USGS SRTM / GMTED2010 · NOAA ETOPO1',
  snapshot:process.env.SENDAI_TERRAIN_DATE || new Date().toISOString().slice(0,10)
};
await writeFile(output,JSON.stringify(relief)+'\n');
console.log(`${buffers.size} 圖磚 · ${width} × ${height} 高程點 · ${Math.min(...elevations)} 至 ${Math.max(...elevations)} 公尺`);
