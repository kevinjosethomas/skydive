#import <Foundation/Foundation.h>
#import <LiveKitWebRTC/LiveKitWebRTC.h>

static void check(BOOL ok, NSString *stage) {
    if (!ok) {
        fprintf(stderr, "Native comparison failed at %s\n", stage.UTF8String);
        exit(1);
    }
}

static void waitFor(dispatch_semaphore_t done) {
    check(dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, 8 * NSEC_PER_SEC)) == 0,
          @"completion timeout");
}
