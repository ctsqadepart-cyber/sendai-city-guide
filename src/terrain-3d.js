import * as THREE from 'three';

/* 由本機高程格網產生地表，不連線至瀏覽時的第三方地圖介面。 */
export function terrainModel(data,project) {
  const empty = {mesh:null,elevate:()=>0,night:()=>{}};
  if (!data || data.elevations?.length !== data.width * data.height) return empty;
  const {bounds,width,height,elevations} = data;
  const [left,top] = project([bounds[0],bounds[3]]);
  const [right,bottom] = project([bounds[2],bounds[1]]);
  const dx = (right - left) / (width - 1), dz = (bottom - top) / (height - 1);
  const vertices = new Float32Array(elevations.length * 3);
  const colors = new Float32Array(vertices.length);
  const raw = i => Math.max(0,elevations[i]);
  const indices = [];
  const shade = [];
  for (let row = 0; row < height; row++) {
    for (let col = 0; col < width; col++) {
      const i = row * width + col;
      vertices.set([left + col * dx,raw(i),top + row * dz],i * 3);
      if (col + 1 < width && row + 1 < height) indices.push(i,i + width,i + 1,i + 1,i + width,i + width + 1);
      const riseX = (raw(row * width + Math.min(width - 1,col + 1)) - raw(row * width + Math.max(0,col - 1))) / (dx * 2);
      const riseZ = (raw(Math.min(height - 1,row + 1) * width + col) - raw(Math.max(0,row - 1) * width + col)) / (dz * 2);
      shade.push(THREE.MathUtils.clamp((1 + .72 * riseX - .47 * riseZ) / Math.hypot(1,riseX,riseZ),.54,1.24));
    }
  }
  const geometry = new THREE.BufferGeometry();
  const colorAttribute = new THREE.BufferAttribute(colors,3);
  geometry.setAttribute('position',new THREE.BufferAttribute(vertices,3));
  geometry.setAttribute('color',colorAttribute);
  geometry.setIndex(indices);
  const mesh = new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({vertexColors:true}));

  function night(enabled) {
    const base = new THREE.Color(enabled ? 0x303a46 : 0x768476);
    const hills = new THREE.Color(enabled ? 0x273a43 : 0x576e60);
    const bare = new THREE.Color(enabled ? 0x43505a : 0x8d8d7b);
    const sea = new THREE.Color(enabled ? 0x163047 : 0x365f72);
    const color = new THREE.Color();
    for (let i = 0; i < elevations.length; i++) {
      const meters = elevations[i];
      if (meters <= 0) color.copy(sea);
      else {
        color.copy(base).lerp(hills,Math.min(1,meters / 410))
          .lerp(bare,THREE.MathUtils.smoothstep(meters,590,1200)).multiplyScalar(shade[i]);
      }
      colorAttribute.setXYZ(i,color.r,color.g,color.b);
    }
    colorAttribute.needsUpdate = true;
  }

  function elevate(x,z) {
    const fx = THREE.MathUtils.clamp((x - left) / dx,0,width - 1);
    const fz = THREE.MathUtils.clamp((z - top) / dz,0,height - 1);
    const col = Math.min(width - 2,Math.floor(fx)), row = Math.min(height - 2,Math.floor(fz));
    const u = fx - col, v = fz - row, i = row * width + col;
    const a = raw(i), b = raw(i + 1), c = raw(i + width), d = raw(i + width + 1);
    return u + v <= 1 ? a + u * (b - a) + v * (c - a) : d + (1 - u) * (c - d) + (1 - v) * (b - d);
  }
  return {mesh,elevate,night};
}
