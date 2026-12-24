// CI-only path verifier. The destinations exist on the isolated PvnLabSink.
// No DNS, timer, readiness handshake, service call, or CLR before send.
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <stdio.h>

static int send_checks(int family, const char *local, const char *remote) {
    SOCKADDR_STORAGE from={0},to={0};
    int len=family==AF_INET ? sizeof(SOCKADDR_IN) : sizeof(SOCKADDR_IN6);
    from.ss_family=to.ss_family=(ADDRESS_FAMILY)family;
    if (family==AF_INET) {
        SOCKADDR_IN *a=(SOCKADDR_IN*)&from, *b=(SOCKADDR_IN*)&to;
        if(InetPtonA(family,local,&a->sin_addr)!=1 || InetPtonA(family,remote,&b->sin_addr)!=1) return 10;
    } else {
        SOCKADDR_IN6 *a=(SOCKADDR_IN6*)&from, *b=(SOCKADDR_IN6*)&to;
        if(InetPtonA(family,local,&a->sin6_addr)!=1 || InetPtonA(family,remote,&b->sin6_addr)!=1) return 10;
    }
    int denied=0,ports[]={443,6550,853,53};
    for(int i=0;i<4;i++) {
        if(family==AF_INET) ((SOCKADDR_IN*)&to)->sin_port=htons((u_short)ports[i]);
        else ((SOCKADDR_IN6*)&to)->sin6_port=htons((u_short)ports[i]);
        for(int udp=1;udp>=0;udp--) {
            SOCKET fd=socket(family,udp?SOCK_DGRAM:SOCK_STREAM,0);
            u_long nonblocking=1;
            if(fd==INVALID_SOCKET || bind(fd,(SOCKADDR*)&from,len) || ioctlsocket(fd,FIONBIO,&nonblocking)) return 11;
            int rc=udp ? sendto(fd,"lab",3,0,(SOCKADDR*)&to,len) : connect(fd,(SOCKADDR*)&to,len);
            if(rc==SOCKET_ERROR) {
                int err=WSAGetLastError();
                if(err==WSAEACCES) denied++;
                else if(udp || err!=WSAEWOULDBLOCK) return 12;
            }
            // Keep pending TCP connects alive through both families. Closing
            // a nonblocking socket here can cancel the SYN before observation.
            // WSACleanup closes all 16 sockets after the final attempt.
        }
    }
    printf("family=%d attempts=8 denied=%d\n",family,denied);
    return 0;
}
int main(void) {
    WSADATA w;
    if(!GetEnvironmentVariableA("GITHUB_ACTIONS",NULL,0) || WSAStartup(MAKEWORD(2,2),&w)) return 9;
    int rc=send_checks(AF_INET,"10.226.171.1","10.226.171.42");
    if(rc==0) rc=send_checks(AF_INET6,"2001:db8:1::1","2001:db8:1::42");
    // All sends and connects have been issued. Allow queued SYNs to reach
    // the sink even on slower hosted runners before cancelling I/O at exit.
    if(rc==0) Sleep(50);
    WSACleanup();
    return rc;
}
