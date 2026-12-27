import tempfile
work = tempfile.TemporaryDirectory()
root = work.name
import subprocess,re,gzip,concurrent.futures
def get(u):
 b=subprocess.check_output(['curl','-fsSL',u])
 return gzip.decompress(b) if b.startswith(b'\x1f\x8b') else b
def fetch(pair):
 i,url=pair
 html=get(url.strip()).decode()
 src=re.search('og:image" content="([^"]+)',html)[1]
 open(root+'/look%d.png'%i,'wb').write(get(src))
with concurrent.futures.ThreadPoolExecutor(4) as pool:list(pool.map(fetch,enumerate(open('looks.txt').readlines()[:4])))
import hashlib,json
sources=[]
for i,url in enumerate(open('looks.txt').readlines()[:4]):
 path=root+'/look%d.png'%i
 sources.append(dict(product=url.strip(),sha256=hashlib.sha256(open(path,'rb').read()).hexdigest(),rights='Store mockup, private review only'))
 name=['I AM BARRIO','FAMILIA'][i//2]
 label=['TEE','HOODIE'][i%2]
 def title(t,y,size,c='white'):
  return f"drawtext=font=DejaVu Sans Bold:text='{t}':fontsize={size}:fontcolor={c}:x=(w-tw)/2:y={y}"
 gold='0xEDBE58'
 vf=','.join(['format=rgba','scale=1080:1080','split[front][base];[base]drawbox=color=0xeeeae1@1:t=fill:replace=1[bg];[bg][front]overlay=format=auto','setsar=1','pad=1080:1920:0:402:0x111111',title('M A X M O N E Y S I X',155,44,gold),title(name,245,89),title(f'0{i+1}   /   {label}',1520,54,gold),title('TEE OR HOODIE?' if i<2 else 'LAREINA.HOMES',1620,66),'fade=in:d=0.10','format=yuv420p'])
 subprocess.run(['ffmpeg','-loglevel','error','-y','-loop','1','-framerate','30','-i',path,'-t','3','-vf',vf,'-preset','veryfast','-threads','3',root+f'/{i}.mp4'],check=True)
open(root+'/list','w').writelines(f'file {i}.mp4\n' for i in range(4))
subprocess.run(['ffmpeg','-loglevel','error','-y','-f','concat','-i',root+'/list','-c','copy','-movflags','faststart','MM6.mp4'],check=True)
json.dump(sources,open('sources.json','w'),indent=2)
