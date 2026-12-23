import sys; sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent.parent)); import radio
mk=lambda n:{'trackName':n,'artistName':'x','trackTimeMillis':60000,'videoId':'v'+n,'trackViewUrl':'https://u'}
def run(title, events=(), qok=lambda n:True, front=lambda t:False, n=4, args=('q',)):
    print('##',title); clk=[0.0]; st={'cur':'','pos':0,'q':[],'state':'stopped','upd':0}; ev=sorted(events,key=lambda e:e[0]); log=[]
    def adv(to):
        while clk[0]<to:
            clk[0]+=.5
            while ev and ev[0][0]<=clk[0]: ev.pop(0)[1](st)
            if st['state']=='playing':
                st['pos']+=.5
                if st['pos']>=60:
                    if st['q']: st.update(cur=st['q'].pop(0),pos=0)
                    else: st.update(cur='',state='stopped')
    radio.time.time=lambda:clk[0]; radio.time.sleep=lambda s:adv(clk[0]+max(s,.5))
    radio.now=lambda:(st['state'],st['cur'],int(60-st['pos']) if st['cur'] else 0)
    def tell(c):
        if c=='next track' and st['q']: st.update(cur=st['q'].pop(0),pos=0,state='playing')
    def queue(s):
        adv(clk[0]+2)
        if qok(s['trackName']): st['q'].insert(0,s['trackName']); return True,'PICKED'
        return False,'NO'
    radio.tell,radio.queue,radio.show,radio.row=tell,queue,lambda s:None,lambda *a:'OFF'
    radio.music_in_front=lambda:front(clk[0]); radio.signed_in=lambda:'me'; radio.YTMusic=lambda:None
    radio.add_history=lambda me,v,t:log.append(f'{t}@{clk[0]:.0f}')
    radio.find_seeds=lambda *a:('start',['s']); radio.radio=lambda yt,seeds,seen:iter([seeds[0]])
    radio.matched=lambda it,c:(mk((list(it)[0] if 0 else x)+str(i)) for x in it for i in range(1,n+1))
    radio.current_song=lambda yt:(mk(st['cur']),st['cur'],[st['cur'].lower()])
    out=[]; radio.emit=lambda k,t,**e:out.append(f"{k}:{t}@{clk[0]:.0f}")
    sys.argv=['r',*args]
    if '--current' in args: st.update(cur='MINE',state='playing')
    try: radio.main()
    except SystemExit as e: out.append(f'EXIT {e}')
    print('  ',' | '.join(out)); print('   history:',log)
user=lambda t:(lambda s:s.update(cur=t,pos=0,state='playing',q=[]))
st=lambda v:(lambda s:s.update(state=v))
run('normal',n=3)
run('pause 100s then resume',[(20,st('paused')),(120,st('playing'))],n=2)
run('user picks X mid-song',[(25,user('X'))],n=3)
run('user skips to next',[(25,lambda s:s.update(cur=s['q'].pop(0),pos=0))],n=3)
run('queue fails',qok=lambda n:n!='s2',n=3)
run('Music in front for 30s',front=lambda t:t<30,n=2)
run('user picks while Music in front',[(10,user('Y'))],front=lambda t:t<15,n=2)
run('quit',[(20,lambda s:s.update(state='quit',cur=''))])
run('stopped by user',[(20,lambda s:s.update(state='stopped',cur=''))])
run('from current',args=('--current',),n=2)
