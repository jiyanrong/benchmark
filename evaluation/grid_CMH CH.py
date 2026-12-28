#!/usr/bin/env python3
"""CMHeap/CountHeap 4-phi 3-tier bounded integer search; resume and serial auto-batches.

Results are NOT proof of the unbounded all-integer 64KB global minimum:
k<=--k-max and d<=--d-max. Memory is a logical model (CountHeap has
allocator-dependent allocations). A hash-insertion failure is recorded
as an error; the original algorithms are not modified.

From WSL project root:
    python3 "evaluation/grid_CMH CH.py" --method CMHeap --dataset 0.3 --configs 1000
    python3 "evaluation/grid_CMH CH.py" --method CMHeap --dataset all --auto --max-hours 2
"""
import argparse, base64, csv, hashlib, heapq, math, subprocess, tempfile, time, zlib
from pathlib import Path

SOURCE_B85 = """c-rkcYjfL1lHc_!#=J5EkPyX}6^9_GiWOIqioH&GeS3GMWwAhDD8K{(7#NV!(fse%-7^3Nq$Dew%eQrv1x!y*cTZ102fVmozyJE~!zcFPZ}0wR!uVa_7P$zwoQ1LAw>)EO%eQun$Hj(cu1GSQ#R=Q+O_JT8Cz;PP?lbOY(fxTYl9VMGTZOS3vAo!9+$`jI@9g4&y?u;uR>Uz3cA*IHU4$Ecp1PU4;eu!3{{nF@0Wi-1C~}spklOY8U$~o2$JTGwPc!DmKD$OF4cKEJxp2ccXMvjsY*oab2oo40asYV1EK;&vj?b5&VDH2D=l{C+`TCkg$!+Ml(Yf3ui`@I95Nwn9JYrin3Vm0ATscQM1&{7~Xa5n#UR3y;P2K1=$zU^^nGVb{_g)8hL6*cx1F~^N&;aDZ2UVSbl4D2|E{{N27~krkRR~+X&joJ?wE{%$Hb7yrapN#;f=<z*a1)ALhiu%&BB?kX0&?;@kEfyuJeIVGl}Rm*C>A1&LeU_(<sO)$25G(d@a7jd?a{Cow9aBMp*(dx&Q`et>?f024fa`)184Rdzn4>VK+^*B{dys+@vKC+juLMzQRI<LCa~W1?-w4<*k`$LMd*Qz#sI%dGqmo@@j|dS|M}C;Z$CMguU?HVA3*byVi|Gv`!B!VjOWh2-|P4L1B)I*`FKT-!J%5bO(J;0qN3#SrQq590t8(<{R)kQm6~O14%^KPVvCz?v$eU;xG1t%$1^e>l8eFA!gF&ml`Fi!%{nt<-2;Pn4b!y7rhNcDS>XxkacmD%k<I>K<JP6Kf;1$y#0!4=hlYj1kA@&TI8wm@bD1O&OFXYgL+(2(H_EwPZF=G6InRWVLnKI62GTMeXD~D?@*ic)xPH&}XN*LkxFV&&WvCh^cPlMsN|Mhg3LH<N!!d7j46Y1oM&X3#CnQ0z858ajCn{_}wgLiGQW_-T+QNtL(_^<YCu?K9HZ9-qebd?*0I^Uy17O~UHop*tZ*~9<JW9a&VrX{8fa)5<!2q61WAwxKChCDHIeQrg{cSlcwpU3;+(XbvIQ8wY+cgyy-=q<E%3|qyYok0N!x)U-z3Yy?fA_8vnlIn~_}`1)KmPju?PzG4xTgc^fF!|mV3=exm32uG0k^a68pitN5YDZCbvd4l`({_o4*O=u@4haFV;FUIwnleZcxx^i_RH@rd9pq?kC+(<yb6|+z%_f2OTJ~+{9ZF`lf7i5QR0v1*}+8SA2B!gr5bZkV?G_)IjC`8%IheJQOq0;r&9W7!2UcP+n)hDTp4hRH_Ptld9O75cDn+>TE{_FYIoI)eNd3Nh@w<vBq_O1TAV0J_cPMiDoZxb`GDRtzJc86yi&FT0=<x+lBaY-np9g0wl_lvRNDUfrlpMr=0V~=q#t0Azi?0j^C5-o-9jX+%^ln+Fv{nhG42=T;+2ZbJty73f1CGY_<+B5jp0B@;I`TVy&n#LflR1v62($tSh*$DcRn!xgp|j+M`(GBZRUy-Q$!IvEOp3E5kk_HXPBPPh&`zhWtN9#3P@x-8NH~`S@0|a1+*Z9Uc-4N2?j5WWsquCU}-JWK4S4A{WcMZzZkjMCd@ID0+C~}aC_S%gz7PKbN<}T!Sdr|QPRnGbc!yS_!69wGTaX0C<fCTcTPd|W;r+QdJ5F4X7Sies~j)o*sRI>$u5=w)ZFg^NW?}sMdyH+u_ul^7fxtJPS_cC2UbSUAxa$)Ub{_%qj`^#<W#bOMG9aNfe065`hx7~1sN`&HzzcgP^ztMRD^{f(3yizX<@XBB0bu}tS`k+9U}z$y&#E+Ra!E3Xc$&(YbGgjNHy~E)K3mmh8aAZICloq>8Rff7J5!1X+r<bfu|u86!QL~0sZ9;WCKd=t>bNOREh{8hjxMX-0pU_HVQ+QunA)W2G&*{H)GQH!1DN=W`Jd|B)HOAl9QYSQkHE3ajC#0S30xFcwk&I;9$8(3gwzYQAYSUfEbH@3ep^GmweWAs*H>XNFARxoFqQs%#LWn+8NR7mnXKDE>;3*GivYvyS|jRFX>iC8w6Epz`*@^9wd=(=~WQDr*4={f73G1Y}UrmR@VnTFM@{AIIc+6bo!<7mDV;R^;Y~$jBd?(r9{`WUXuoS@!_Oolm)C_HChiBjP<?%)6xp(*`KK*trQCStU_wEK2wcJtw<J#2U)@C=|v{)>rdC2Koj1i<4R#NXq}-X1j_;8^}>?&p#vUwZCd(pwMk5f$8oJG>HpDHheu0P5)b<RvZ>In4!{a#CUe-hzwQqD<L+?mGXt*#?k>lso}|l?wU6~JVwNQ>7O~BOwj9028KMEzx#-E-X+Z{Rm>neydRoWq!aM>1Uba5sKIPcbGM{@94vavUU<Md)7C4qwbw#2o(f{?-2tsJtG3TH?FdGfJte}5In$+^$<Eilk>90(ORU-VCQ=kOO?2<drPG?VelrpH}oLOefT+4*uM>J3V)Ib<24n(KT9?qECt^+Ht29xsvW=<eL<L%^pD_0-1V3B|Z0I9d+w~$*Yob)()X_-Yqo~>i}!1@Y_`4_|a#3<jo>g9Ye#}nA9EbZPITWB<FjgP$NK*yk+*j4ssp>V)dDS6|xmc7LboRQMVVngaJ6z4N#&t(P=@8&=v%T)po@1B#tw-z!y*nzmgm-!#f-`gsC6Kfz2(l!!!DP@(zPgwq?IlK&n&rRgCjgv%Pnr?kJBu|-dy!2kPeyb!ScU?lO!mSFn$A~h5n$&qT)5n9Qf>gFy+p=CWe98(D?A5JZ8ie+#8tt-E4(j`>My`g9&RCSV<(-0N!EKhhBCwuY2(%f$b3H*SB!p01=7L`tHKj1gCzE9uyV?EM8sG{pyEtg~wKh&&zL$;MPd|QQo*T!BU<qWN7U_i?Yk4m?7QH>eqv+NkS_GRq{jXo??d4$f!s&m5dKlAPI*WLGD*|TlyA<@qeKr`q0qgQW3%M!zD$T}@I%{Hbfwjnqe(}oF#y?d-5@YlOo8aqP^aqTtEOU1^gV7vmqwOmC(tKmpg^-4T3Y-_9Tfps!4S|)!9(@*ot%1<rG-@OX@roo(i#(_d6XOG&?oH!{meA+q&8h^Uot_;Yy7xsMIV2T|i;oyvb$hnT(cwivhGX{de%!zZ@x}O2`GA|R*}lGFE#f@9jbY0hn6UMWYB<%T5NRP6;9OwKvP@H7652Rt?%~gL+NwU6SW0FKoXdj4^2wVaEvBv)ihIlFDVX&x^x?0!S!Dc60ht_}glxf*UmThP`e0*;M7YsH*^^ZVJ-m5Y1W<*8r-f*DH~=KT6bkNzd6>i&ytq+htp=9sa?8!QB~$!jlcu>91Pgf&zsW6BK#^Ny6aS1`_MxE?Fp&l9ah=OrEW7nAO7$Ih-I6b3^9JA-&i7B4T9LcAd{TZmn|hnCvQc7FR3X|Iyb_<D$hYtgn(le@wgg1K1iLBtwa@xr2Q%em`j-R9n-0o#GnmuS$iZ-KA!YoMA_1ehB~Mxo$8$^as4-rVm(ew)<mf0qNoWwl<=lKBdoDuqHjY8uotC$0$w=jG+HHir02uDI^@MuLu!8v7zMj)wk=xl6<j}bsiq*JzONQHunEYHsIl&sw@Dfi1`TkIb6Fgr02qLCqTVO09Ot#(Q=N>V)n%&DPN??tg>c|XZP*^DQmkDKZU%OpJ0ozdD@XbWZMMVwYsJu6Gw!J#dcDvgiWF#pfaB#Nrg1wP7q*azDD|Jq=C-kf(2f1ETc12hkgHhXrq%FtKBrcI#$J#&oZigSltkDdQ155nJ52Jb6JEF^8$znFcm7t@W&+{tViI8Wx{*h3g5U|?!URk~Gt=<o>4wYz0xp8m`Lpp{ft^P_&z-c<EN0d3FS}-m?PbYA?MI_ku-~S=?f~zGTvl)1iq)nk#nmiX(Tr&n^J-NC9Oelpo==3cNXd%6=+%PJD8@%T05I6u(dI&_e46*4G>0}ZoJEN`<F!4BzEQEvl2t677|NiO6kDpj;IyJn_RZD)=Z%tZNN8U04smx{$;2|jlsc?=U%~fzlg>{@!HV^f35KO1vS>IKl!6|5X3K~fe2@INzP<qONXztR$WYb9IKbzsBw^mPIJ$LGfIZ~Cp)%V*d+40PQh{vufAbm2El)8p|z8qeS`;*JD*?rv|_T{ACtrm<GzAqm;RaQ@Gl6Xs@Na9t+XjsyC{WujFZW<}xIl8pfy$TG_sP+k4Hrs=`H^pdD#vf2Ab`c_s3tl#z54j|LBqM!N-yp4qhmk=J2_D*MkTlzE(&n^wVRMhNe02r|oTx23_Jh`_qFC}&pdpjCZC8>>ly0~33Ms2<05I|6r=;p?3Cax|YYCK`R_j!?p!JPT3qu$dCHcu}6?$O)%SNRe1_pnxDcajqYS+FxvwY2k7buNd@}T8oXWB}BiPNKtGP|MyG}W&;<S!bY%)Frp-H0Vys7scGf6GNnqol%VGho#D4E%V4zHBNv)HMoK#BwP=i8b;coyG%+^P;*nX#9Y~FEST@3#8OJGXy^uq1jV6an_&*J^9eQfaj&g<N+o90o};oL_MOJ#~e!cC8>fhO%*6<psTN)p{{VrhyY~TU@n;YpHf5FPe)NWGjt~B;!C9)<rd&Ucvo?1Xmq3gZ(IAft^L2+nvB`dU4vC=&8+-A8BlFAj$gQ7?+)+n0v8u|yJh8KAI_e;Z^iK0{Q_><u46BWfEP{T9xURhQm+(*FE{FkSyZ*ld#AahmGC7|m0(m?N|$<+f7~S&WEqdjl>9vY>SROVP~RXgM>QF2bvr6&>4LP~u5U$W&I2c}rJHV730jH??Kd=zGJ!2~L%EH%PxD;Aa|N8PLu+i<ntHvcG0NXbRB1SMa98DyuME8+xav;^=0vena+w!|FJ0Dd(#o91>f?p_<YaKPb~SL)Zgw^7q@C=-fLC);oeLGZPn5S*aLTe)uRVcL8iY{LT7!{=wJb%`5{F`{KG><j_}#l^8K>YfbRaqP+tvk?N#Vv7+&V6ykEEy$`eddmmo=p-h*BGk9yL(XOsZC7>bV-Ims0gtU=<hYebP6NXTeZTXE8{tR~e0P<H_1;m9o%HyKF%$`Hw_HU1)WiI=t`x8Gi@yMD;{Z`r89VYzkhZD%N&8s|RLXsMfzhs9{!Bn9HNn@1;qu-YP2cz^FfKRF&$~8GZd)jb0A=eaGo5*O!izJ5ML6Mo3nDULBY9D5?6mG)r#5OsF5L<$!K%?P#_Oom@4f*<Cf<;ZU|i0FsqFKvW`ZX$H)yjufEfJGF#h%nklpN|w8}2K@X7Y!WZ>mfqG?Uy8LIz4`Ie^)HK`KK$*i))*h}PMO345;2LR#-)^Ug)U>+LL+<m+GsBiXJ|n9L$Zf&2(i?!FA-^)Cd!{y_3dwEN!3PWsNJ_8KYsX#&3BnJby*a}0mj__1KrmdSO"""
PHIS=(0.0001,0.0002,0.0005,0.001)
TIERS=(0.50,0.70,0.95)
ALPHAS=('0.3','0.5','0.6','0.9','1.5','2.1','2.5','3.0')
BUDGET=65536
INF=2**60


def memory_lower(kind,k,d,w):
    if kind=='cm':return 32*k+(40 if k%2 else 64)+8+20*d+4*d*w
    return 40*k+104+32*d+8+4*d*w


def truth_counts(dat):
    from collections import Counter
    data=Counter()
    with dat.open('rb') as f:
        while chunk:=f.read(13*131072):
            if len(chunk)%13:raise RuntimeError('DAT not aligned to 13 bytes')
            for i in range(0,len(chunk),13):data[chunk[i:i+4]]+=1
    n=sum(data.values())
    return [sum(v>phi*n for v in data.values()) for phi in PHIS]


def existing(path):
    done=set();best={(t,j):INF for t in range(4) for j in range(3)}
    if not path.exists():return done,best,0
    with path.open(newline='') as f:
        for row in csv.DictReader(f):
            if not row.get('heap_capacity'):continue
            k,d,w=(int(row[x]) for x in ('heap_capacity','depth','width'))
            done.add((k,d,w))
            if row.get('status')!='ok':continue
            phi=float(row['phi']);t=min(range(4),key=lambda x:abs(PHIS[x]-phi))
            if abs(PHIS[t]-phi)>1e-8:raise ValueError('foreign phi in '+str(path))
            p=float(row['precision']);r=float(row['recall']);m=int(row['memory_bytes'])
            for j,tier in enumerate(TIERS):
                if p>=tier and r>=tier:best[t,j]=min(best[t,j],m)
    return done,best,len(done)


def candidate_stream(kind,hhs,kmax,dmax,memcap):
    # Heap merge of all integer-width streams; memory_lower is nondecreasing per stream.
    heap=[]
    min_k=min((math.ceil(0.5*h) for h in hhs if h),default=None)
    if min_k is None:return
    for k in range(max(2,min_k),kmax+1):
        for d in range(1,dmax+1):
            m=memory_lower(kind,k,d,1)
            if m<=memcap:heapq.heappush(heap,(m,k,d,1))
    while heap:
        m,k,d,w=heapq.heappop(heap)
        yield m,k,d,w
        next_m=m+4*d
        if next_m<=memcap:heapq.heappush(heap,(next_m,k,d,w+1))


def needed_mask(hhs,best,m,k):
    mask=0
    for t,h in enumerate(hhs):
        if not h:continue
        for j,tier in enumerate(TIERS):
            if k>=math.ceil(tier*h) and m<best[t,j]:
                mask|=1<<t;break
    return mask


def make_tasks(kind,hhs,done,best,kmax,dmax,memcap,maxconfigs,taskfile):
    selected=0;last_m=0;exhausted=True;start=time.monotonic()
    with taskfile.open('w') as f:
        for m,k,d,w in candidate_stream(kind,hhs,kmax,dmax,memcap):
            mask=needed_mask(hhs,best,m,k)
            if not mask:continue
            if (k,d,w) in done:continue
            if selected>=maxconfigs:
                exhausted=False;break
            f.write(f'{k} {d} {w} {mask}\n')
            selected+=1;last_m=m
    print(f'[PLAN] {kind} selected={selected}, last_lower_bound={last_m}B, scan_seconds={time.monotonic()-start:.1f}, plan_exhausted={exhausted}',flush=True)
    return selected,exhausted


def summary(kind,alpha,out,hhs,exhausted,kmax,dmax,memcap):
    algo='CMHeap' if kind=='cm' else 'CountHeap'
    _,best,completed=existing(out)
    summ=out.with_name(f'Zipf_{alpha}_three_levels_summary.csv')
    rows=[]
    for t,phi in enumerate(PHIS):
        for j,tier in enumerate(TIERS):
            mem=best[t,j]
            if hhs[t]==0:status='NO_TRUE_HH'
            elif mem<INF:status=('FOUND_IN_BOUNDED_DOMAIN' if exhausted and memcap==BUDGET else 'BEST_OBSERVED_NOT_PROVEN_GLOBAL')
            elif exhausted and memcap==BUDGET:status='NOT_FOUND_IN_BOUNDED_DOMAIN'
            else:status='INCOMPLETE'
            rows.append(dict(algorithm=algo,dataset=f'Zipf_{alpha}',phi=f'{phi:.4f}',level=tier,truth_hh=hhs[t],best_memory_bytes='' if mem==INF else mem,status=status,configs_recorded=completed,k_max=kmax,d_max=dmax,memory_cap_bytes=memcap,memory_model='logical_estimate'))
    # Per-dataset summary to avoid overwriting data from another Zipf.
    with summ.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
    # Refresh consolidated 8-Zipf x 4-phi x 3-tier (96-row) report.
    consolidated=out.with_name(f'{algo}_three_levels_summary.csv')
    combined=[]
    for a in ALPHAS:
        per=out.with_name(f'Zipf_{a}_three_levels_summary.csv')
        if per.exists():
            with per.open(newline='') as fin:combined.extend(csv.DictReader(fin))
        else:
            for phi in PHIS:
                for level in TIERS:
                    combined.append(dict(algorithm=algo,dataset=f'Zipf_{a}',phi=f'{phi:.4f}',level=level,truth_hh='',best_memory_bytes='',status='INCOMPLETE',configs_recorded=0,k_max=kmax,d_max=dmax,memory_cap_bytes=memcap,memory_model='logical_estimate'))
    with consolidated.open('w',newline='') as fout:
        writer=csv.DictWriter(fout,fieldnames=rows[0].keys());writer.writeheader();writer.writerows(combined)
    print('[SUMMARY]',consolidated,'rows=',len(combined),'status=',{status:sum(x['status']==status for x in combined) for status in set(x['status'] for x in combined)},flush=True)


def build(project):
    hdr=project/'algorithms/Elasticsketch/ElasticSketchCode/src/CPU/heap_addon/common'
    assert (hdr/'BOBHash32.cpp').is_file(),f'Missing {hdr}'
    source=zlib.decompress(base64.b85decode(SOURCE_B85.encode()))
    cache=Path(tempfile.gettempdir())/'hh_heap_formal_v1'
    cache.mkdir(exist_ok=True)
    src=cache/'heap_search.cpp';src.write_bytes(source)
    target=cache/'heap_search'
    stamp=cache/'stamp.txt';signature=hashlib.sha256(source+(hdr/'BOBHash32.cpp').read_bytes()).hexdigest()
    if not target.is_file() or not stamp.exists() or stamp.read_text()!=signature:
        cmd=['g++','-std=c++17','-O2','-march=native','-I',str(hdr),str(src),str(hdr/'BOBHash32.cpp'),'-o',str(target)]
        print('[COMPILE] one-time build in /tmp',flush=True)
        subprocess.run(cmd,check=True);stamp.write_text(signature)
    return target


def run_one(args,project,exe,alpha,kind,deadline=None):
    dat=project/f'datasets/converted/zipf_{alpha}_2m.dat'
    if not dat.is_file():raise FileNotFoundError(dat)
    outdir=project/'results/NEW_ZIPF_3LEVEL'/('CMHeap' if kind=='cm' else 'CountHeap')
    outdir.mkdir(parents=True,exist_ok=True)
    outfile=outdir/f'Zipf_{alpha}_integer_results.csv'
    hhs=truth_counts(dat)
    print(f'\n[DATASET] {kind} Zipf_{alpha} trueHH={hhs}',flush=True)
    rounds=0
    while True:
        if deadline is not None and time.monotonic()>=deadline:
            print(f'[TIME_LIMIT] {kind} Zipf_{alpha}: stopping between batches; saved CSV retained.',flush=True)
            return False
        done,best,n=existing(outfile)
        print(f'[RESUME] saved={n} best_memory_B={[tuple(best[t,j] if best[t,j]<INF else None for j in range(3)) for t in range(4)]}',flush=True)
        with tempfile.TemporaryDirectory(prefix='hh_heap_tasks_') as tmp:
            tasks=Path(tmp)/'tasks.tsv';bounds=Path(tmp)/'bounds.tsv'
            count,exhausted=make_tasks(kind,hhs,done,best,args.k_max,args.d_max,args.memory_kb*1024,args.configs,tasks)
            with bounds.open('w') as f:
                for t in range(4):f.write(' '.join(str(best[t,j]) for j in range(3))+'\n')
            if count:
                print(f'[RUN] {kind} Zipf_{alpha} batch={rounds+1} configs={count} append={outfile.exists()}',flush=True)
                # C++ appends and flushes after EACH configuration; Ctrl+C preserves rows.
                subprocess.run([str(exe),kind,str(dat),str(tasks),str(outfile),str(bounds),'1' if outfile.exists() else '0'],check=True)
            else:
                print('[SKIP] no remaining eligible tasks in the selected bounded domain',flush=True)
        # A generated task list uses PRE-batch accuracy bounds. If it was truncated,
        # dynamic early stops inside C++ may have made all later tasks unnecessary.
        # The next auto iteration re-plans using freshly measured winners.
        summary(kind,alpha,outfile,hhs,exhausted,args.k_max,args.d_max,args.memory_kb*1024)
        rounds+=1
        if exhausted:
            print(f'[DOMAIN_DONE] {kind} Zipf_{alpha}: all still-eligible configurations in the BOUNDED domain evaluated or pruned.',flush=True)
            return True
        if not args.auto:
            print(f'[BATCH_PAUSED] {kind} Zipf_{alpha}: rerun same command to resume, or add --auto.',flush=True)
            return False
        if count==0:
            raise RuntimeError('Planner reported 0 tasks but not exhausted; refusing infinite loop')


def main():
    ap=argparse.ArgumentParser(description='Bounded integer CMHeap/CountHeap memory search; no global minimality claim')
    ap.add_argument('--method',choices=('CMHeap','CountHeap','both'),default='CMHeap')
    ap.add_argument('--dataset',choices=ALPHAS+('all',),default='0.3')
    ap.add_argument('--configs',type=int,default=300,help='maximum new configurations per batch; positive')
    ap.add_argument('--auto',action='store_true',help='repeat bounded-domain batches automatically, sequentially; Ctrl+C safe')
    ap.add_argument('--max-hours',type=float,default=0,help='optional elapsed-time limit for this launch (0=unlimited); stops between batches')
    ap.add_argument('--k-max',type=int,default=1024)
    ap.add_argument('--d-max',type=int,default=8)
    ap.add_argument('--memory-kb',type=int,default=64)
    args=ap.parse_args()
    if args.configs<1 or args.k_max<2 or args.d_max<1 or not 1<=args.memory_kb<=64 or args.max_hours<0:
        ap.error('invalid bounds')
    project=Path(__file__).resolve().parents[1]
    exe=build(project)
    deadline=time.monotonic()+3600*args.max_hours if args.max_hours else None
    for kind in (('cm','count') if args.method=='both' else (('cm',) if args.method=='CMHeap' else ('count',))):
        for a in (ALPHAS if args.dataset=='all' else (args.dataset,)):
            if deadline is not None and time.monotonic()>=deadline:
                print('[TIME_LIMIT] Overall time budget reached; resume by rerunning same command.',flush=True)
                return
            complete=run_one(args,project,exe,a,kind,deadline)
            if deadline is not None and not complete and time.monotonic()>=deadline:
                return
    print('\n[NOTICE] BOUNDED DOMAIN ONLY: k<=',args.k_max,'d<=',args.d_max,'memory<=',args.memory_kb,'KB. No all-integer global-optimal claim. CountHeap memory is a logical estimate.')

if __name__=='__main__':main()
