// Independent, synthetic offers from the public LiveKit WebRTC framework.
// No capture devices, signaling service, external ICE servers, or local descriptions.
#import <Foundation/Foundation.h>
#import <LiveKitWebRTC/LiveKitWebRTC.h>

_Static_assert(LKRTCSdpSemanticsUnifiedPlan == 1, "SDP semantics changed");
_Static_assert(LKRTCBundlePolicyMaxBundle == 2, "BUNDLE enum changed");
_Static_assert(LKRTCRtpTransceiverDirectionSendRecv == 0, "direction enum changed");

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

static NSArray *preferred(LKRTCPeerConnectionFactory *factory, NSString *kind, NSArray *names) {
    NSMutableArray *result = [NSMutableArray array];
    for (LKRTCRtpCodecCapability *codec in [factory rtpSenderCapabilitiesForKind:kind].codecs) {
        if ([names containsObject:codec.name.lowercaseString]) [result addObject:codec];
    }
    check(result.count > 0, kind);
    return result;
}

int main(void) {
    @autoreleasepool {
        LKRTCPeerConnectionFactory *factory = [[LKRTCPeerConnectionFactory alloc] init];
        LKRTCConfiguration *config = [[LKRTCConfiguration alloc] init];
        config.iceServers = @[];
        config.sdpSemantics = LKRTCSdpSemanticsUnifiedPlan;
        config.bundlePolicy = LKRTCBundlePolicyMaxBundle;
        LKRTCMediaConstraints *constraints = [[LKRTCMediaConstraints alloc]
            initWithMandatoryConstraints:nil optionalConstraints:nil];
        LKRTCPeerConnection *pc = [factory peerConnectionWithConfiguration:config
            constraints:constraints delegate:nil];
        check(pc != nil, @"peer creation");

        LKRTCRtpTransceiverInit *settings = [[LKRTCRtpTransceiverInit alloc] init];
        settings.direction = LKRTCRtpTransceiverDirectionSendRecv;
        settings.streamIds = @[@"skydive"];
        LKRTCAudioTrack *audio = [factory audioTrackWithTrackId:@"audio"];
        LKRTCVideoTrack *video = [factory videoTrackWithSource:factory.videoSource trackId:@"screen"];
        LKRTCRtpTransceiver *a = [pc addTransceiverWithTrack:audio init:settings];
        LKRTCRtpTransceiver *v = [pc addTransceiverWithTrack:video init:settings];
        check([a setCodecPreferences:preferred(factory, kLKRTCMediaStreamTrackKindAudio, @[@"opus"]) error:NULL], @"Opus");
        check([v setCodecPreferences:preferred(factory, kLKRTCMediaStreamTrackKindVideo, @[@"h264", @"rtx"]) error:NULL], @"H264");
        LKRTCDataChannelConfiguration *options = [[LKRTCDataChannelConfiguration alloc] init];
        options.isNegotiated = YES;
        options.channelId = 0;
        LKRTCDataChannel *channel = [pc dataChannelForLabel:@"" configuration:options];
        check(channel != nil, @"channel");
        dispatch_semaphore_t done = dispatch_semaphore_create(0);
        __block NSString *synthetic = nil;
        [pc offerForConstraints:constraints completionHandler:^(LKRTCSessionDescription *s, NSError *err) {
            if (!err) synthetic = s.sdp;
            dispatch_semaphore_signal(done);
        }];
        waitFor(done);
        check(synthetic.length > 0, @"offer");
        [pc close];

        // Use a fresh receive-only peer to evaluate the SDK offer.
        pc = [factory peerConnectionWithConfiguration:config constraints:constraints delegate:nil];
        channel = [pc dataChannelForLabel:@"" configuration:options];
        check(channel != nil, @"answer channel");
        NSData *input = [NSFileHandle.fileHandleWithStandardInput readDataToEndOfFile];
        NSString *other = [[NSString alloc] initWithData:input encoding:NSUTF8StringEncoding];
        check(other.length > 0, @"synthetic Python input");
        LKRTCSessionDescription *remote = [[LKRTCSessionDescription alloc]
            initWithType:LKRTCSdpTypeOffer sdp:other];
        __block BOOL accepted = NO;
        [pc setRemoteDescription:remote completionHandler:^(NSError *err) {
            accepted = !err;
            dispatch_semaphore_signal(done);
        }];
        waitFor(done);
        check(accepted, @"accept Python offer");
        __block NSString *answer = nil;
        [pc answerForConstraints:constraints completionHandler:^(LKRTCSessionDescription *s, NSError *err) {
            if (!err) answer = s.sdp;
            dispatch_semaphore_signal(done);
        }];
        waitFor(done);
        check(answer.length > 0, @"answer");
        [pc close];
        // Pipe synthetic data to the local comparison process only.
        NSData *result = [NSJSONSerialization dataWithJSONObject:@[synthetic, answer] options:0 error:NULL];
        [NSFileHandle.fileHandleWithStandardOutput writeData:result];
    }
    return 0;
}
