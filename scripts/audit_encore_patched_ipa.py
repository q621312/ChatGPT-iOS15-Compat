#!/usr/bin/env python3
"""Read-only audit of an Encore-exported iOS IPA; never rewrites bundle bytes."""
from __future__ import annotations
import argparse, hashlib, json, plistlib, struct, zipfile
from pathlib import PurePosixPath
from typing import Any

LC_LOAD_DYLIB=0x0C
LC_ID_DYLIB=0x0D
LC_LOAD_WEAK_DYLIB=0x80000018
LC_RPATH=0x8000001C
LC_REEXPORT_DYLIB=0x8000001F
LC_LAZY_LOAD_DYLIB=0x20
LC_LOAD_UPWARD_DYLIB=0x80000023
LC_BUILD_VERSION=0x32
LC_VERSION_MIN_IPHONEOS=0x25
DYLIB_COMMANDS={LC_LOAD_DYLIB:'strong',LC_LOAD_WEAK_DYLIB:'weak',LC_REEXPORT_DYLIB:'reexport',LC_LAZY_LOAD_DYLIB:'lazy',LC_LOAD_UPWARD_DYLIB:'upward'}

def version(v:int)->str:
    return f"{(v>>16)&0xffff}.{(v>>8)&0xff}.{v&0xff}"

def _slice(data:bytes)->tuple[bytes,int,int]:
    if len(data)<4: raise ValueError('too short for Mach-O')
    magic_be=struct.unpack_from('>I',data,0)[0]
    if magic_be in (0xCAFEBABE,0xCAFEBABF):
        is64=magic_be==0xCAFEBABF
        n=struct.unpack_from('>I',data,4)[0]
        off=8
        for _ in range(n):
            if is64:
                cputype,subtype,offset,size,align,res=struct.unpack_from('>iiQQII',data,off); off+=32
            else:
                cputype,subtype,offset,size,align=struct.unpack_from('>iiIII',data,off); off+=20
            if cputype==0x0100000c:
                return data[offset:offset+size],cputype,subtype
        raise ValueError('fat Mach-O has no arm64 slice')
    magic=struct.unpack_from('<I',data,0)[0]
    if magic!=0xFEEDFACF: raise ValueError('unsupported/non-64-bit Mach-O')
    cputype,subtype=struct.unpack_from('<ii',data,4)
    return data,cputype,subtype

def parse_macho(data:bytes)->dict[str,Any]:
    b,cpu,sub=_slice(data)
    magic,cpu,sub,filetype,ncmds,sizeofcmds,flags,reserved=struct.unpack_from('<IiiIIIII',b,0)
    off=32; deps=[]; rpaths=[]; minos=[]; ids=[]; errors=[]
    for idx in range(ncmds):
        if off+8>len(b): raise ValueError('load command header outside slice')
        cmd,cmdsize=struct.unpack_from('<II',b,off)
        if cmdsize<8 or off+cmdsize>len(b): raise ValueError(f'invalid load command size at {idx}')
        if cmd in DYLIB_COMMANDS or cmd==LC_ID_DYLIB:
            nameoff=struct.unpack_from('<I',b,off+8)[0]
            if nameoff>=cmdsize: raise ValueError('dylib name offset outside command')
            end=b.find(b'\0',off+nameoff,off+cmdsize)
            if end<0: raise ValueError('unterminated dylib name')
            name=b[off+nameoff:end].decode('utf-8','replace')
            if cmd==LC_ID_DYLIB: ids.append(name)
            else: deps.append({'name':name,'kind':DYLIB_COMMANDS[cmd],'command':hex(cmd)})
        elif cmd==LC_RPATH:
            po=struct.unpack_from('<I',b,off+8)[0]
            end=b.find(b'\0',off+po,off+cmdsize)
            if po<cmdsize and end>=0: rpaths.append(b[off+po:end].decode('utf-8','replace'))
        elif cmd==LC_BUILD_VERSION:
            platform,minv,sdk,ntools=struct.unpack_from('<IIII',b,off+8)
            minos.append({'kind':'build_version','platform':platform,'minimum':version(minv),'sdk':version(sdk)})
        elif cmd==LC_VERSION_MIN_IPHONEOS:
            minv,sdk=struct.unpack_from('<II',b,off+8)
            minos.append({'kind':'version_min_iphoneos','platform':2,'minimum':version(minv),'sdk':version(sdk)})
        off+=cmdsize
    return {'cpu_type':hex(cpu),'cpu_subtype':hex(sub),'file_type':filetype,'load_command_count':ncmds,'min_os_commands':minos,'dependencies':deps,'rpaths':rpaths,'install_names':ids,'parse_errors':errors}

def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()

def audit(path:str)->dict[str,Any]:
    with zipfile.ZipFile(path) as z:
        bad=z.testzip()
        if bad: raise ValueError(f'corrupt ZIP member: {bad}')
        names=z.namelist(); plists={}
        for n in names:
            if n.endswith('/Info.plist') or n=='Payload/ChatGPT.app/Info.plist':
                try: plists[n]=plistlib.loads(z.read(n))
                except Exception: pass
        def nearest_plist(p:str):
            parent=str(PurePosixPath(p).parent)
            while parent not in ('.',''):
                candidate=parent+'/Info.plist'
                if candidate in plists: return candidate,plists[candidate]
                parent=str(PurePosixPath(parent).parent)
            return None,{}
        images=[]
        for n in names:
            if n.endswith('/') or n.endswith('/Info.plist'): continue
            try:
                with z.open(n) as f: head=f.read(4)
                if len(head)<4: continue
                m=struct.unpack('<I',head)[0]
                mbe=struct.unpack('>I',head)[0]
                if m!=0xFEEDFACF and mbe not in (0xCAFEBABE,0xCAFEBABF): continue
                parsed=parse_macho(z.read(n))
                plist_path,pl=nearest_plist(n)
                images.append({'path':n,'bundle_info_plist':plist_path,'bundle_id':pl.get('CFBundleIdentifier'),'bundle_executable':pl.get('CFBundleExecutable'),'plist_minimum_os':pl.get('MinimumOSVersion'),'macho':parsed})
            except Exception as e:
                images.append({'path':n,'parse_error':str(e)})
        encore_files=[n for n in names if '/Frameworks/e/' in n and (n.endswith('.dylib') or n.endswith('.framework'))]
        target=[x for x in images if x.get('path','').endswith('/ChatGPT') or x.get('path','').endswith('/ChatGPT.framework/ChatGPT') or x.get('path','').endswith('/OpenAIXPlat.framework/OpenAIXPlat')]
        load_graph = {}
        for image in images:
            if 'macho' not in image: continue
            for dep in image['macho']['dependencies']:
                if 'Frameworks/e/' in dep['name'] or 'EncoreUIKit16' in dep['name'] or 'EncoreApps16' in dep['name']:
                    row = load_graph.setdefault(dep['name'], {'kind': dep['kind'], 'referenced_by': []})
                    row['referenced_by'].append(image['path'])
        return {'archive':{'entry_count':len(names),'zip_test':'passed','sha256':sha256_file(path),'ipa_path_not_recorded':True},'encore_embedded_files':encore_files,'load_graph':load_graph,'image_count':len(images),'parse_error_count':sum('parse_error' in x for x in images),'images':images,'primary_images':target}

def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('ipa'); ap.add_argument('--json'); a=ap.parse_args()
    result=audit(a.ipa); out=json.dumps(result,indent=2,sort_keys=True)
    if a.json: open(a.json,'w',encoding='utf-8').write(out+'\n')
    print(f"ZIP: {result['archive']['zip_test']} ({result['archive']['entry_count']} entries)")
    print(f"Mach-O images: {result['image_count']}; parse errors: {result['parse_error_count']}")
    print('SHA-256: '+result['archive']['sha256'])
    print('Encore embedded: '+', '.join(result['encore_embedded_files']))
    print('Encore load graph:')
    for name, row in sorted(result['load_graph'].items()): print(f"  {row['kind']:8} {name} <- {len(row['referenced_by'])} image(s)")
    for x in result['primary_images']:
        m=x['macho']; print(f"\n{x['path']}\n  plist min OS={x['plist_minimum_os']} Mach-O min OS={m['min_os_commands']}\n  rpaths={m['rpaths']}\n  Encore deps={[d for d in m['dependencies'] if 'Encore' in d['name'] or '/Frameworks/e/' in d['name']]}")
    if result['parse_error_count']: raise SystemExit(2)
if __name__=='__main__': main()
