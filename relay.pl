# 127.0.0.1 inside Asterisk only. Multiplex binary AudioSocket TCP over docker exec.
use strict;
use warnings;
use IO::Socket::INET;
use IO::Select;
use Socket qw(IPPROTO_TCP TCP_NODELAY);
use Time::HiRes qw(time);
binmode STDIN;
binmode STDOUT;
$SIG{PIPE}='IGNORE';
$|=1;
my $listen=IO::Socket::INET->new(LocalAddr=>'127.0.0.1',LocalPort=>19078,Listen=>8,ReuseAddr=>1) or die "listen: $!";
my $sel=IO::Select->new($listen,\*STDIN);
my (%sk,%buf,%born);
my $serial=0;
sub writeall {
    my ($f,$s)=@_;
    my $pos=0;
    while($pos<length $s){
        my $n=syswrite($f,$s,length($s)-$pos,$pos);
        return 0 unless $n;
        $pos+=$n;
    }
    return 1;
}
sub emit {
    my ($id,$data)=@_;
    writeall(\*STDOUT,pack('NN',$id,length $data).$data) or exit;
}
sub drop {
    my ($id)=@_;
    return unless exists $sk{$id};
    my $f=delete $sk{$id};
    $sel->remove($f);close $f;
    delete $buf{$id};delete $born{$id};
    emit($id,'');
}
my $incoming='';
emit(0,'READY');
while(1){
    for my $fh ($sel->can_read(1)){
        if ($fh==$listen){
            my $c=$listen->accept();next unless $c;
            if(keys(%sk)>=1){close $c;next}
            $c->setsockopt(IPPROTO_TCP,TCP_NODELAY,1);
            $sel->add($c);$serial++;$sk{$serial}=$c;$born{$serial}=time();next;
        }
        # A previous event in this ready list may have dropped the same call.
        # An undefined descriptor must never be treated as stdin (fd 0).
        my $fd=fileno($fh);
        next unless defined $fd;
        my $n=sysread($fh,my $s,32768);
        if($fd==0){
            exit unless $n;
            $incoming.=$s;
            while(length($incoming)>=8){
                my ($id,$len)=unpack('NN',$incoming);
                die 'oversize' if $len>32768;
                last if length($incoming)<8+$len;
                substr($incoming,0,8,'');
                my $data=substr($incoming,0,$len,'');
                next unless exists $sk{$id};
                if($len<2){drop($id);next}
                drop($id) unless writeall($sk{$id},$data);
            }
            next;
        }
        my ($id)=grep { $sk{$_}==$fh } keys %sk;
        next unless defined $id;
        unless($n){drop($id);next}
        $buf{$id}.=$s;
        while(length($buf{$id})>=3){
            my ($k,$l)=unpack('Cn',$buf{$id});
            last if length($buf{$id})<3+$l;
            my $pkt=substr($buf{$id},0,3+$l,'');
            emit($id,$pkt);
        }
    }
    for my $id(keys %born){drop($id) if time()-$born{$id}>180}
}
