// Local receive-only video peer. The simulation protocol is a test fixture.
#import "native_common.h"

@interface Probe : NSObject <LKRTCVideoRenderer, LKRTCDataChannelDelegate>
@property(atomic) int contrast;
@property(atomic) BOOL requested;
@property(atomic) BOOL interrupt;
@property(atomic) BOOL acknowledged;
@end

@implementation Probe
- (void)setSize:(CGSize)size {}
- (void)renderFrame:(LKRTCVideoFrame *)frame {
    if (!frame || self.contrast) return;
    id<LKRTCI420Buffer> image = [frame.buffer toI420];
    if (image.width != 160 || image.height != 120) return;
    int delta = 0;
    for (int row = 0; row < image.height; ++row) {
        const uint8_t *line = image.dataY + row * image.strideY;
        for (int x = 0; x < 80; ++x) delta += (int)line[x+80] - (int)line[x];
    }
    int mean = delta / (80 * 120);
    if (abs(mean) > 100) self.contrast = mean;
}

- (void)dataChannelDidChangeState:(LKRTCDataChannel *)channel {}
- (void)dataChannel:(LKRTCDataChannel *)channel didReceiveMessageWithBuffer:(LKRTCDataBuffer *)buffer {
    check(!buffer.isBinary, @"outbound message format");
    NSDictionary *event = [NSJSONSerialization JSONObjectWithData:buffer.data options:0 error:NULL];
    check([event isKindOfClass:NSDictionary.class] && [event[@"event_id"] length], @"outbound envelope");
    if ([event[@"type"] isEqual:@"input.text.append"]) {
        check([event[@"source"] isEqual:@"typed"], @"input source");
        if (!self.requested) {
            check([event[@"text"] isEqual:@"inspect"], @"input");
            self.requested = YES;
        } else {
            check([event[@"text"] isEqual:@"interrupt"], @"interruption");
            self.interrupt = YES;
        }
    } else {
        check([event[@"type"] isEqual:@"computer.command.results"] &&
              [event[@"results"] isEqual:@[@{@"command_id":@"direction", @"status":@"succeeded"}]],
              @"command result");
        self.acknowledged = YES;
    }
}
@end

static void until(BOOL (^condition)(void), NSString *stage) {
    NSDate *deadline = [NSDate dateWithTimeIntervalSinceNow:10];
    while (!condition()) {
        check(deadline.timeIntervalSinceNow > 0, stage);
        [NSRunLoop.currentRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.01]];
    }
}

static void sendEvent(LKRTCDataChannel *channel, NSDictionary *event, BOOL binary) {
    NSData *bytes = [NSJSONSerialization dataWithJSONObject:event options:0 error:NULL];
    check([channel sendData:[[LKRTCDataBuffer alloc] initWithData:bytes isBinary:binary]], @"event");
}

int main(void) {
    @autoreleasepool {
        NSFileHandle *input = NSFileHandle.fileHandleWithStandardInput;
        NSData *payload = [input readDataToEndOfFile];
        NSString *offer = [[NSString alloc] initWithData:payload encoding:NSUTF8StringEncoding];
        check([offer containsString:@"m=video "] && ![offer containsString:@"m=audio "], @"video only");
        LKRTCPeerConnectionFactory *factory = [[LKRTCPeerConnectionFactory alloc] init];
        LKRTCConfiguration *config = [[LKRTCConfiguration alloc] init];
        config.iceServers = @[];
        config.sdpSemantics = LKRTCSdpSemanticsUnifiedPlan;
        config.bundlePolicy = LKRTCBundlePolicyMaxBundle;
        LKRTCMediaConstraints *constraints = [[LKRTCMediaConstraints alloc]
            initWithMandatoryConstraints:nil optionalConstraints:nil];
        LKRTCPeerConnection *pc = [factory peerConnectionWithConfiguration:config
            constraints:constraints delegate:nil];
        LKRTCDataChannelConfiguration *options = [[LKRTCDataChannelConfiguration alloc] init];
        options.isNegotiated = YES;
        options.channelId = 0;
        LKRTCDataChannel *channel = [pc dataChannelForLabel:@"" configuration:options];
        check(channel != nil, @"channel");
        Probe *probe = [Probe new];
        channel.delegate = probe;
        dispatch_semaphore_t done = dispatch_semaphore_create(0);
        LKRTCSessionDescription *remote = [[LKRTCSessionDescription alloc]
            initWithType:LKRTCSdpTypeOffer sdp:offer];
        [pc setRemoteDescription:remote completionHandler:^(NSError *err) {
            check(!err, @"offer");
            dispatch_semaphore_signal(done);
        }];
        waitFor(done);
        LKRTCVideoTrack *video = (LKRTCVideoTrack *)pc.receivers.firstObject.track;
        check([video isKindOfClass:LKRTCVideoTrack.class], @"video track");
        [video addRenderer:probe];
        __block LKRTCSessionDescription *answer = nil;
        [pc answerForConstraints:constraints completionHandler:^(LKRTCSessionDescription *s, NSError *err) {
            check(!err && s != nil, @"answer");
            answer = s;
            dispatch_semaphore_signal(done);
        }];
        waitFor(done);
        [pc setLocalDescription:answer completionHandler:^(NSError *err) {
            check(!err, @"local description");
            dispatch_semaphore_signal(done);
        }];
        waitFor(done);
        until(^BOOL{ return pc.iceGatheringState == LKRTCIceGatheringStateComplete; }, @"ICE gathering");
        NSData *line = [NSJSONSerialization dataWithJSONObject:@[pc.localDescription.sdp] options:0 error:NULL];
        [NSFileHandle.fileHandleWithStandardOutput writeData:line];
        puts("");
        fflush(stdout);
        until(^BOOL{ return channel.readyState == LKRTCDataChannelStateOpen; }, @"channel open");
        sendEvent(channel, @{@"type":@"session.created", @"session":@{@"id":@"local-video"}}, NO);
        until(^BOOL{ return probe.requested && probe.contrast != 0; }, @"typed input and video");
        // First send a provisional action. The client must withhold its result.
        NSDictionary *pending = @{@"op":@"ready", @"command_id":@"pending",
            @"command":@{@"type":@"computer.text", @"text":@"wait"}};
        sendEvent(channel, @{@"type":@"computer.commands", @"batch_seq":@1, @"updates":@[pending]}, NO);
        until(^BOOL{ return probe.interrupt; }, @"interrupt after delivery");
        NSDictionary *cancel = @{@"op":@"cancelled", @"command_id":@"pending"};
        sendEvent(channel, @{@"type":@"computer.commands", @"batch_seq":@2, @"updates":@[cancel]}, NO);

        NSString *step = probe.contrast > 0 ? @"right" : @"left";
        NSDictionary *command = @{@"type":@"computer.text", @"text":step};
        NSDictionary *ready = @{@"op":@"ready", @"command_id":@"direction", @"command":command};
        sendEvent(channel, @{@"type":@"computer.commands", @"batch_seq":@3, @"updates":@[ready]}, YES);
        until(^BOOL{ return probe.acknowledged; }, @"acknowledgment");
        printf("%d\n", probe.contrast);
        fflush(stdout);
        [video removeRenderer:probe];
        [pc close];
    }
    return 0;
}
