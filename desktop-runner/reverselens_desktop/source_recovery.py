"""Read-only local source inventory and package-specific decompilation."""
from __future__ import annotations
import hashlib, html, json, os, shutil, stat, subprocess, time, zipfile
from pathlib import Path, PurePosixPath

class SourceRecoveryError(ValueError): pass
SOURCE={".c",".h",".cpp",".cc",".cs",".vb",".java",".kt",".js",".mjs",".ts",".tsx",".html",".css",".py",".pyi",".go",".rs",".swift",".m",".mm",".php",".rb",".sh",".ps1",".sql",".qml",".lua",".smali",".jsx",".mjs",".kts"}
ARCHIVES={".zip",".jar",".war",".ear",".aar",".apk",".aab",".apks",".apkm",".xapk",".nupkg",".whl",".pyz",".appx",".msix",".vsix"}
NATIVE={".exe",".dll",".sys",".ocx",".so",".dylib",".elf"}
MAX_FILES=20000

def _within(p, root):
    try: p.relative_to(root); return True
    except ValueError: return False

def _slug(s): return "".join(c if c.isalnum() or c in "-_." else "_" for c in s)[:80] or "item"

def _hash(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()

def _is_native_path(path):
    if path.suffix.lower() in NATIVE:
        return True
    try:
        with path.open("rb") as stream:
            magic=stream.read(4)
        return (
            magic == b"MZ" or magic == b"\x7fELF"
            or magic in {
                bytes((0xfe, 0xed, 0xfa, 0xce)),
                bytes((0xfe, 0xed, 0xfa, 0xcf)),
                bytes((0xce, 0xfa, 0xed, 0xfe)),
                bytes((0xcf, 0xfa, 0xed, 0xfe)),
            }
        )
    except OSError:
        return False

def _kind(p):
    s=p.suffix.lower()
    if s in SOURCE:return "source"
    if s==".map":return "source-map"
    if s in ARCHIVES or s==".asar":return "archive"
    if s in {".class",".pyc",".dex"}:return "bytecode"
    if _is_native_path(p):return "native-binary"
    return "other"
def _scan(root,out,origin,max_files,max_bytes):
    rows=[]; archives=[]; total=copybytes=0; errors=[]
    stack=[root]
    while stack:
        folder=stack.pop()
        try: entries=list(os.scandir(folder))
        except OSError:continue
        for e in entries:
            p=Path(e.path)
            try:
                if e.is_symlink() or _within(p.resolve(),out.resolve()):continue
                if e.is_dir(follow_symlinks=False):stack.append(p);continue
                if not e.is_file(follow_symlinks=False):continue
                if len(rows)>=max_files:errors.append("file_limit_reached");break
                size=p.stat().st_size
                if total+size>max_bytes:errors.append("scan_size_limit_reached");break
                total+=size; rel=p.relative_to(root).as_posix(); kind=_kind(p); copied=None
                if p.suffix.lower() in SOURCE|{".map"} and copybytes+size<=256*1024*1024 and size<=32*1024*1024:
                    dst=out/"recovered"/"source-files"/_slug(origin)/Path(*PurePosixPath(rel).parts)
                    dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dst);copied=dst.relative_to(out).as_posix();copybytes+=size
                rows.append({"path":rel,"origin":origin,"name":p.name,"kind":kind,"size_bytes":size,"sha256":_hash(p) if size<512*1024*1024 else None,"copied_source":copied})
                if kind=="archive":archives.append(p)
            except OSError as ex:errors.append(f"{p}: {ex}")
    return rows,archives,total,copybytes,errors

def extract_zip(archive,out):
    """Safe ZIP package extraction: rejects path traversal, drive paths and symlinks."""
    out.mkdir(parents=True,exist_ok=True); n=total=0; skipped=[]; errors=[]
    try:
        with zipfile.ZipFile(archive) as z:
            members=z.infolist()[:8000]
            for m in members:
                raw=m.filename.replace("\\","/"); rel=PurePosixPath(raw)
                if not raw or rel.is_absolute() or any(x in {"",".",".."} for x in rel.parts) or (rel.parts and ":" in rel.parts[0]):
                    skipped.append(raw[:120]);continue
                mode=(m.external_attr>>16)&65535
                if stat.S_ISLNK(mode) or m.is_dir():continue
                if m.file_size>512*1024*1024 or total+m.file_size>512*1024*1024:skipped.append("size_limit");break
                dst=out.joinpath(*rel.parts)
                if not _within(dst.resolve(),out.resolve()):skipped.append("path_escape");continue
                dst.parent.mkdir(parents=True,exist_ok=True)
                with z.open(m) as src,dst.open("wb") as target:
                    copied=0
                    for block in iter(lambda:src.read(1024*1024),b""):
                        copied+=len(block)
                        if copied>m.file_size or total+copied>512*1024*1024:raise SourceRecoveryError("archive size limit")
                        target.write(block)
                n+=1;total+=copied
    except (OSError,zipfile.BadZipFile) as ex:return {"status":"failed","error":str(ex)}
    return {"status":"succeeded" if n else "empty","files_extracted":n,"bytes_extracted":total,"skipped":skipped[:100],"errors":errors}

def _which(*names):
    for n in names:
        p=shutil.which(n)
        if p:return p

def _run(cmd,timeout=300):
    started=time.perf_counter()
    try:
        r=subprocess.run(cmd,shell=False,capture_output=True,text=True,errors="replace",timeout=timeout,check=False)
        return {"code":r.returncode,"stdout":r.stdout[:2000000],"stderr":r.stderr[-3000:],
                "duration_seconds":round(time.perf_counter()-started,4)}
    except subprocess.TimeoutExpired:
        return {"code":None,"status":"timed_out","duration_seconds":round(time.perf_counter()-started,4)}
    except OSError as ex:
        return {"code":None,"status":"failed","error":str(ex),"duration_seconds":round(time.perf_counter()-started,4)}

def _tools():
    import importlib.util
    t={k:_which(*v) for k,v in {
        "ilspy":("ilspycmd","ilspycmd.exe"),"jadx":("jadx","jadx.bat","jadx.exe"),
        "asar":("asar","asar.cmd","asar.exe"),"pycdc":("pycdc","pycdc.exe"),"rizin":("rizin","rizin.exe","rz"),
        "apktool":("apktool","apktool.bat","apktool.exe"),
        "pylingual":("pylingual","pylingual.exe"),
        "pyinstxtractor-ng":("pyinstxtractor-ng","pyinstxtractor-ng.exe"),
        "reko":("reko","reko.exe"),
        "die":("diec","diec.exe"),"floss":("floss","floss.exe"),"capa":("capa","capa.exe"),
        "java":("java","java.exe")}.items()}
    for key,env in (("vineflower","REVERSE_LENS_VINEFLOWER_JAR"),("cfr","REVERSE_LENS_CFR_JAR"),("procyon","REVERSE_LENS_PROCYON_JAR")):
        value=os.getenv(env)
        t[key]=str(Path(value).expanduser()) if value and Path(value).expanduser().is_file() else None
    try:
        t["angr"]="python-module:angr" if importlib.util.find_spec("angr") else None
    except (ImportError, ValueError):
        t["angr"]=None
    gh=os.getenv("GHIDRA_HOME")
    paths=[Path(gh)/"support"/"analyzeHeadless.bat",Path(gh)/"support"/"analyzeHeadless"] if gh else []
    t["ghidra"]=next((str(path) for path in paths if path.is_file()),None) or _which("analyzeHeadless.bat","analyzeHeadless")
    return t

def _decompile(files,out,t,native):
    out.mkdir(parents=True,exist_ok=True); result={}
    def run_group(key,candidates,command,ext,timeout=300):
        rows=[]
        if t.get(key):
            for i,p in enumerate(candidates):
                d=out/key/f"{i+1:02d}-{_slug(p.stem)}";d.mkdir(parents=True,exist_ok=True)
                r=_run(command(p,d),timeout);found=list(d.rglob("*"+ext)) if ext else [x for x in d.rglob("*") if x.is_file()]
                rows.append({"input":str(p),"status":"succeeded" if r["code"]==0 and found else r.get("status","partial"),"files":len(found),"output":str(d),"duration_seconds":r.get("duration_seconds"),"stderr":r.get("stderr","")})
        result[key]={"status":"unavailable" if not t.get(key) else "succeeded" if any(x["status"]=="succeeded" for x in rows) else "not_applicable" if not candidates else "partial","results":rows}
    # .NET managed assemblies -> reconstructed C#.
    managed=[]
    try:
        import pefile
        for p in files:
            if p.suffix.lower() in {".dll",".exe"}:
                pe=pefile.PE(str(p),fast_load=True); i=pefile.DIRECTORY_ENTRY.get("IMAGE_DIRECTORY_ENTRY_COM_DESCRIPTOR",14)
                if pe.OPTIONAL_HEADER.DATA_DIRECTORY[i].Size:managed.append(p)
                pe.close()
    except Exception:pass
    run_group("ilspy",managed[:10],lambda p,d:[t["ilspy"],"-p","-o",str(d),str(p)],".cs")
    # JVM: both Vineflower and CFR.
    jvm=[p for p in files if p.suffix.lower() in {".jar",".war",".ear",".class"}][:10]
    for k in ("vineflower","cfr"):
        if t.get(k) and t.get("java"):
            run_group(k,jvm,lambda p,d,k=k:[t["java"],"-jar",t[k],"--folder",str(p),str(d)] if k=="vineflower" else [t["java"],"-jar",t[k],str(p),"--outputdir",str(d)],".java")
        else:result[k]={"status":"unavailable","results":[]}
    # Android APK/DEX/AAB -> reconstructed Java and smali.
    android=[p for p in files if p.suffix.lower() in {".apk",".dex",".aab",".apks",".apkm",".xapk",".aar"}][:8]
    run_group("jadx",android,lambda p,d:[t["jadx"],"--output-dir",str(d),str(p)],".java",600)
    # Python bytecode -> approximate .py.
    pyc=[p for p in files if p.suffix.lower()==".pyc"][:20];rows=[]
    if t.get("pycdc"):
        for i,p in enumerate(pyc):
            d=out/"pycdc"/f"{i+1:02d}-{_slug(p.stem)}.py";d.parent.mkdir(parents=True,exist_ok=True);r=_run([t["pycdc"],str(p)])
            d.write_text(r.get("stdout",""),encoding="utf-8")
            rows.append({"input":str(p),"status":"succeeded" if r["code"]==0 and d.stat().st_size else "partial","output":str(d),"duration_seconds":r.get("duration_seconds")})
    result["pycdc"]={"status":"unavailable" if not t.get("pycdc") else "succeeded" if any(x["status"]=="succeeded" for x in rows) else "not_applicable" if not pyc else "partial","results":rows}
    # Electron ASAR -> unpacked JS/HTML/resources.
    asars=[p for p in files if p.suffix.lower()==".asar"][:8];rows=[]
    if t.get("asar"):
        for i,p in enumerate(asars):
            d=out/"asar"/f"{i+1:02d}-{_slug(p.stem)}";d.mkdir(parents=True,exist_ok=True);r=_run([t["asar"],"extract",str(p),str(d)])
            rows.append({"input":str(p),"status":"succeeded" if r["code"]==0 and any(d.rglob("*")) else "partial","files":sum(x.is_file() for x in d.rglob("*")),"output":str(d),"duration_seconds":r.get("duration_seconds")})
    result["asar"]={"status":"unavailable" if not t.get("asar") else "succeeded" if any(x["status"]=="succeeded" for x in rows) else "not_applicable" if not asars else "partial","results":rows}
    # Native executable pseudocode is opt-in.
    bins=[p for p in files if _is_native_path(p)][:4]
    if native and t.get("ghidra"):
        script=Path(__file__).resolve().parents[2]/"scripts"/"ghidra"/"ExportFunctions.java";rows=[]
        if script.is_file():
            for i,p in enumerate(bins):
                d=out/"ghidra"/f"{i+1:02d}-{_slug(p.stem)}";project=d/"project";export=d/"functions.json";project.mkdir(parents=True,exist_ok=True)
                cmd=[t["ghidra"],str(project),"ReverseLens_"+_slug(p.stem),"-import",str(p),"-scriptPath",str(script.parent),"-postScript",script.name,str(export),"300","-deleteProject"]
                if t["ghidra"].lower().endswith((".bat",".cmd")):cmd=[os.getenv("COMSPEC","cmd.exe"),"/d","/s","/c",subprocess.list2cmdline(cmd)]
                r=_run(cmd,900);rows.append({"input":str(p),"status":"succeeded" if r["code"]==0 and export.is_file() else "partial","output":str(export) if export.is_file() else None,"duration_seconds":r.get("duration_seconds")})
        result["ghidra"]={"status":"succeeded" if any(x["status"]=="succeeded" for x in rows) else "partial" if bins else "not_applicable","results":rows}
    else:result["ghidra"]={"status":"not_requested"}
    if native and t.get("rizin"):
        rows=[]
        for i,p in enumerate(bins):
            d=out/"rizin"/f"{i+1:02d}-{_slug(p.stem)}.c";r=_run([t["rizin"],"-q","-A","-c","s entry0; pdg",str(p)],300);text=r.get("stdout","")
            if text.strip():
                d.parent.mkdir(parents=True,exist_ok=True);d.write_text("/* Rizin + rz-ghidra pseudocode; not original source. */\n"+text,encoding="utf-8")
            rows.append({"input":str(p),"status":"succeeded" if r["code"]==0 and text.strip() else r.get("status","partial"),"output":str(d) if text.strip() else None,"duration_seconds":r.get("duration_seconds")})
        result["rizin"]={"status":"succeeded" if any(x["status"]=="succeeded" for x in rows) else "not_applicable" if not bins else "partial","results":rows,"requires_plugin":"rz-ghidra"}
    else:result["rizin"]={"status":"not_requested"}
    from .source_recovery_addons import run_additional_engines
    result.update(run_additional_engines(files,out/"additional",t,native=native))
    return result

def _triage(files,out,t):
    result={};bins=[p for p in files if _is_native_path(p)][:5]
    for k,args in (("die",["--json"]),("floss",["--json"]),("capa",["-j"])):
        if not t.get(k):result[k]={"status":"unavailable"};continue
        rows=[]
        for i,p in enumerate(bins):
            r=_run([t[k],*args,str(p)]);d=out/k/f"{i+1:02d}-{_slug(p.name)}.txt"
            if r.get("stdout"):d.parent.mkdir(parents=True,exist_ok=True);d.write_text(r["stdout"],encoding="utf-8")
            rows.append({"input":str(p),"code":r["code"],"artifact":str(d) if r.get("stdout") else None})
        result[k]={"status":"succeeded" if any(x["code"]==0 for x in rows) else "partial" if bins else "not_applicable","results":rows,"purpose":"binary triage, not source decompilation"}
    return result

def _browser(out,rows):
    links=[(r["copied_source"],r["name"],r["path"],r["kind"]) for r in rows if r.get("copied_source")]
    for folder in (out/"recovered",out/"decompiled",out/"extracted",out/"asar",out/"ghidra",out/"rizin",out/"additional"):
        if folder.exists():
            links.extend((p.relative_to(out).as_posix(),p.name,p.relative_to(out).as_posix(),"reconstructed/extracted") for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in SOURCE|{".txt",".json"})
    body="".join(f'<tr data-q="{html.escape(n+" "+path+" "+kind,quote=True)}"><td>{html.escape(kind)}</td><td><a href="{html.escape(h,quote=True)}">{html.escape(n)}</a></td><td><code>{html.escape(path)}</code></td></tr>' for h,n,path,kind in links[:12000])
    page='<!doctype html><meta charset="utf-8"><title>ReverseLens source browser</title><h1>Recovered files</h1><input id="q" placeholder="Filter files"><table><tr><th>Type</th><th>File</th><th>Path</th></tr>'+body+'</table><script>const q=document.getElementById("q");q.oninput=()=>{for(const r of document.querySelectorAll("tr[data-q]"))r.hidden=!r.dataset.q.toLowerCase().includes(q.value.toLowerCase())}</script>'
    (out/"source-browser.html").write_text(page,encoding="utf-8")
    (out/"source-recovery.code-workspace").write_text(json.dumps({"folders":[{"path":"."}]},indent=2),encoding="utf-8")


def _extract_source_maps(files,out):
    """Materialize embedded original source code from local JavaScript source maps."""
    root=out/"recovered"/"source-maps"; reports=[]; extracted=0; total_bytes=0
    for index,p in enumerate(files):
        if p.suffix.lower()!=".map": continue
        report={"path":str(p),"status":"unreadable","embedded_sources":0,"written_files":0}
        try:
            if p.stat().st_size>10*1024*1024:
                report["status"]="skipped_oversize";reports.append(report);continue
            data=json.loads(p.read_text(encoding="utf-8-sig"))
            sources=data.get("sources",[]) if isinstance(data,dict) else []
            contents=data.get("sourcesContent",[]) if isinstance(data,dict) else []
            if not isinstance(contents,list):
                report["status"]="no_embedded_sources";reports.append(report);continue
            report["status"]="parsed"
            base=root/f"{index+1:04d}-{_slug(p.stem)}"
            for number,content in enumerate(contents[:4000]):
                if not isinstance(content,str) or not content:continue
                encoded=content.encode("utf-8")
                if total_bytes+len(encoded)>256*1024*1024:
                    report["status"]="partial_size_limit";break
                source_name=sources[number] if number<len(sources) and isinstance(sources[number],str) else f"source-{number}.js"
                normalized=source_name.replace("\\","/").lstrip("/")
                parts=[_slug(part) for part in PurePosixPath(normalized).parts if part not in {"",".",".."}]
                if not parts:parts=[f"source-{number}.js"]
                relative=Path(*parts)
                if not relative.suffix:relative=relative.with_suffix(".js")
                target=base/relative
                target.parent.mkdir(parents=True,exist_ok=True)
                target.write_text(content,encoding="utf-8")
                extracted+=1;total_bytes+=len(encoded);report["written_files"]+=1
            report["embedded_sources"]=sum(1 for item in contents if isinstance(item,str) and item)
        except (OSError,json.JSONDecodeError,UnicodeDecodeError) as ex:
            report["error"]=f"{type(ex).__name__}: {ex}"
        reports.append(report)
    return {"reports":reports,"embedded_source_files_written":extracted,"embedded_source_bytes":total_bytes}

def run_source_recovery(input_path:Path,output_dir:Path,*,max_files:int=MAX_FILES,max_total_mb:int=4096,extract_archives:bool=True,decompile:bool=True,native:bool=False,analysis:bool=False):
    raw=input_path.expanduser()
    if raw.is_symlink():raise SourceRecoveryError("Symlink input is not accepted.")
    source=raw.resolve()
    if not source.exists():raise SourceRecoveryError("Input does not exist.")
    root=source.parent if source.is_file() else source
    if not root.is_dir():raise SourceRecoveryError("Use an application directory or executable path.")
    out=output_dir.expanduser().resolve()
    if _within(out,root.resolve()):raise SourceRecoveryError("Output directory must be outside the application directory.")
    if not 1<=max_files<=100000 or not 64<=max_total_mb<=32768:raise SourceRecoveryError("Scan limits outside safe range.")
    out.mkdir(parents=True,exist_ok=True);started=time.time()
    rows,archives,scanned,copied,errors=_scan(root,out,"application",max_files,max_total_mb*1024*1024)
    files=[root/r["path"] for r in rows if (root/r["path"]).is_file()];archive_reports=[];extracted=[]
    if extract_archives:
        for i,p in enumerate(archives[:40]):
            if p.suffix.lower()==".asar":continue
            d=out/"extracted"/f"{i+1:02d}-{_slug(p.stem)}";r=extract_zip(p,d);archive_reports.append({"archive":str(p),**r})
            if r.get("files_extracted"):extracted.append(d)
    for d in extracted:
        extra,_,_,n,errs=_scan(d,out,"archive-"+d.name,max_files,max_total_mb*1024*1024);rows.extend(extra);copied+=n;errors.extend(errs)
        files.extend(d/r["path"] for r in extra if (d/r["path"]).is_file())
    tools=_tools();dec=_decompile(files,out/"decompiled",tools,native) if decompile else {"status":"not_requested"}
    asar_dirs=[Path(r["output"]) for r in dec.get("asar",{}).get("results",[]) if r.get("output") and r.get("status")=="succeeded"]
    for d in asar_dirs:
        extra,_,_,n,errs=_scan(d,out,"asar-"+d.name,max_files,max_total_mb*1024*1024);rows.extend(extra);copied+=n;errors.extend(errs)
        files.extend(d/r["path"] for r in extra if (d/r["path"]).is_file())
    triage=_triage(files,out/"analysis",tools) if analysis else {"status":"not_requested"}
    maps=_extract_source_maps(files,out)
    original=sum(r["kind"]=="source" for r in rows);copied_count=sum(bool(r.get("copied_source")) for r in rows)
    reconstructed=sum(1 for f in (out/"decompiled",out/"extracted",out/"asar",out/"ghidra",out/"rizin",out/"additional") if f.exists() for p in f.rglob("*") if p.is_file() and p.suffix.lower() in SOURCE)
    result={"status":"succeeded" if copied_count or reconstructed or any(r.get("files_extracted") for r in archive_reports) else "partial","input":str(source),"application_root":str(root),"files_inventoried":len(rows),"bytes_scanned":scanned,"original_source_detected":original,"original_source_copied":copied_count,"reconstructed_source_files":reconstructed,"archive_extraction":archive_reports,"source_maps":maps,"tools":{k:"available" if v else "unavailable" for k,v in tools.items()},"decompilers":dec,"binary_triage":triage,"errors":errors[:200],"started_at":started,"finished_at":time.time(),"limitations":["Exact source is available only when source ships with the application or is embedded in source maps.","Decompiler output is reconstructed; comments, names and project metadata may be lost.","Native pseudocode is not original C/C++/Rust/Go source.","Protected or obfuscated code may remain unavailable; target is scanned read-only."]}
    (out/"file-inventory.json").write_text(json.dumps(rows,indent=2),encoding="utf-8");(out/"manifest.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    (out/"source-recovery.md").write_text("# ReverseLens source-recovery report\n\n"+json.dumps(result,indent=2)+"\n",encoding="utf-8")
    _browser(out,rows);return result
