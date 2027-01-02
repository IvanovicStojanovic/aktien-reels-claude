// Explosion, Rauch und Feuer als echte Volumen im Shader gerechnet.
const KOPF = `precision highp float; varying vec2 uv_; uniform float t; uniform float s;
float h(vec3 p){p=fract(p*.3183099+.1);p*=17.;return fract(p.x*p.y*p.z*(p.x+p.y+p.z));}
float n(vec3 x){vec3 i=floor(x),f=fract(x);f=f*f*(3.-2.*f);return mix(mix(mix(h(i),h(i+vec3(1,0,0)),f.x),mix(h(i+vec3(0,1,0)),h(i+vec3(1,1,0)),f.x),f.y),mix(mix(h(i+vec3(0,0,1)),h(i+vec3(1,0,1)),f.x),mix(h(i+vec3(0,1,1)),h(i+vec3(1,1,1)),f.x),f.y),f.z);}
float fbm(vec3 p){float a=.5,r=0.;for(int i=0;i<5;i++){r+=a*n(p);p=p*2.03+1.7;a*=.5;}return r;}
vec3 glut(float k){return mix(mix(vec3(.5,.03,.0),vec3(1.,.33,.03),smoothstep(0.,.45,k)),vec3(1.,.93,.62),smoothstep(.45,1.,k));}
`;
const MARSCH = dichte => KOPF + dichte + `
void main(){vec3 o=vec3(uv_*1.25,2.2),d=vec3(0,0,-1);float ca=cos(.55),sa=sin(.55);mat3 m=mat3(1,0,0,0,ca,-sa,0,sa,ca);o=m*o;d=m*d;
 vec3 c=vec3(0);float a=0.,z,w;vec3 L=normalize(vec3(-.55,.8,.35));
 for(int i=0;i<80;i++){vec3 p=o+d*(1.0+float(i)*.031);float q=dichte(p,z);if(q<.01)continue;float S=0.;for(int k=1;k<5;k++)S+=dichte(p+L*(.07*float(k)),w);
   float T=exp(-S*.62);vec3 f=mix(vec3(.055,.05,.055),vec3(.80,.74,.68),T)+vec3(.02,.03,.05);f=mix(f,glut(z)*(.75+.9*z),smoothstep(.06,.42,z));f+=glut(.35)*.25*smoothstep(.0,.3,z);
   float al=1.-exp(-q*.42);c+=(1.-a)*al*f;a+=(1.-a)*al;if(a>.985)break;}
 c=c/max(a,.001);gl_FragColor=vec4(pow(clamp(c,0.,1.),vec3(.82)),smoothstep(.02,.95,a));}`;
const EXPLOSION = MARSCH(`float dichte(vec3 p,out float hz){hz=0.;float e=1.-pow(1.-min(1.,t*2.8),3.);float r=.16+.60*e+.14*t;vec3 q=p-vec3(0.,-.12+.46*t,0.);if(length(q)>r*1.75&&p.y>-.2)return 0.;
 vec3 b=p*2.5+vec3(0,-t*1.9,s);float w=fbm(b+.9*fbm(b*1.7))-.5,f=fbm(p*8.5+vec3(0,-t*3.,s))-.5;float k=length(q*vec3(1.,1.08,1.))-r*(.80+1.55*w+.5*f);float v=clamp(-k*5.,0.,1.);
 float st=BODEN*(1.-smoothstep(.07,.24+.1*w,length(p.xz)))*smoothstep(-.72,-.5,p.y)*(1.-smoothstep(.0,.35,p.y))*smoothstep(.15,.4,t);v=max(v,st*clamp(.5+1.8*w+f,0.,1.));
 float ring=exp(-pow((length(p.xz)-.95*e)*7.,2.))*smoothstep(-.72,-.62,p.y)*(1.-smoothstep(-.58,-.42,p.y))*(1.-smoothstep(.25,.7,t));float staub=ring*clamp(.45+1.6*w+f,0.,1.)*.45*BODEN;bool nurStaub=staub>v;v=max(v,staub);
 float aus=smoothstep(.45,1.,t);v*=smoothstep(aus*.95-.25,aus*.95+.12,.5+1.1*w+.5*f);v*=1.-smoothstep(.9,1.,t);
 hz=clamp(1.28-t*2.15+1.7*w+.5*f-.35*length(q)/r+.25*smoothstep(0.,.5,-k/r),0.,1.)*(1.-smoothstep(.42,.72,t));if(nurStaub)hz*=.25;return v*3.2;}`);
const RAUCH = MARSCH(`float dichte(vec3 p,out float hz){float y=(p.y+.9)/1.8;hz=0.;if(y<0.||y>1.)return 0.;float a=6.2831*t;vec2 m=vec2(.30*y*y+.05*sin(y*5.-a),.05*cos(y*4.-a));float r=.07+.40*pow(y,.85);if(length(p.xz-m)>r*1.7)return 0.;
 vec3 q=vec3(p.x-m.x,p.y*.9,p.z-m.y)*3.4;float f=mix(fbm(q+vec3(0,-t*3.,s)),fbm(q+vec3(0,-(t-1.)*3.,s)),t);float g=mix(fbm(q*2.7+vec3(0,-t*8.,s)),fbm(q*2.7+vec3(0,-(t-1.)*8.,s)),t)-.5;
 float v=clamp((r*(.15+1.75*f+.55*g)-length(p.xz-m))*7.,0.,1.)*smoothstep(0.,.04,y)*(1.-smoothstep(.45,1.,y+.5*(f-.5)));hz=clamp(.95-y*4.2+1.2*(f-.5),0.,1.);return v*2.3;}`);
const FEUER = MARSCH(`float dichte(vec3 p,out float hz){float y=(p.y+.8)/1.5;hz=0.;if(y<0.||y>1.)return 0.;vec3 q=vec3(p.x*3.4,p.y*2.1,p.z*3.4);float f=mix(fbm(q+vec3(0,-t*4.,s)),fbm(q+vec3(0,-(t-1.)*4.,s)),t);float g=mix(fbm(q*2.3+vec3(0,-t*9.,s)),fbm(q*2.3+vec3(0,-(t-1.)*9.,s)),t)-.5;
 float r=.60*pow(1.-y,.75)*clamp(-.25+2.5*f+.9*g,0.,1.5)+.02;float v=clamp((r-length(p.xz))*6.,0.,1.)*smoothstep(0.,.1,y);hz=clamp(.98-y*.85+1.1*(f-.5)-.55*length(p.xz)/.6,.16,1.);return v*1.5;}`);
const streifen = (frag, bilder, px, sp) => (R, T) => {
  const s = new T.Scene(), c = new T.OrthographicCamera(-1, 1, 1, -1, 0, 1), m = new T.ShaderMaterial({ uniforms: { t: { value: 0 }, s: { value: 3.7 } }, transparent: true, blending: T.NoBlending, premultipliedAlpha: false, toneMapped: false,
    vertexShader: 'varying vec2 uv_;void main(){uv_=position.xy;gl_Position=vec4(position.xy,0.,1.);}', fragmentShader: frag.replace('gl_FragColor=vec4(', 'gl_FragColor=vec4(').replace(/;}$/, ';gl_FragColor.rgb*=gl_FragColor.a;}') });
  s.add(new T.Mesh(new T.PlaneGeometry(2, 2), m)); R.setSize(px, px);
  const o = document.createElement('canvas'); o.width = px * sp; o.height = px * Math.ceil(bilder / sp); const x = o.getContext('2d');
  for (let i = 0; i < bilder; i++) { m.uniforms.t.value = (i + .5) / bilder; R.render(s, c); x.drawImage(R.domElement, (i % sp) * px, Math.floor(i / sp) * px); }
  return o.toDataURL('image/webp', .88);
};
export const EFFEKTE = { explosion: streifen(EXPLOSION.replaceAll('BODEN', '1.'), 30, 300, 6), luftexplosion: streifen(EXPLOSION.replaceAll('BODEN', '0.'), 24, 240, 6), rauch: streifen(RAUCH, 20, 240, 5), feuer: streifen(FEUER, 16, 200, 4) };
