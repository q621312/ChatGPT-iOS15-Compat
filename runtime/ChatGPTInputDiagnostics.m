#import <UIKit/UIKit.h>
#import <objc/runtime.h>

static NSString *GPTClassChain(id object) {
    if (!object) return @"(nil)";
    NSMutableArray<NSString *> *names = [NSMutableArray array];
    for (Class cls = object_getClass(object); cls; cls = class_getSuperclass(cls)) {
        [names addObject:NSStringFromClass(cls)];
        if (names.count >= 12) break;
    }
    return [names componentsJoinedByString:@" -> "];
}

static void GPTInspectView(UIView *view, NSMutableArray<UIView *> *responders) {
    if (!view) return;
    if (view.isFirstResponder) [responders addObject:view];
    for (UIView *child in view.subviews) GPTInspectView(child, responders);
}

static void GPTDumpComposerResponder(void) {
    UIApplication *application = UIApplication.sharedApplication;
    NSMutableArray<UIView *> *responders = [NSMutableArray array];
    for (UIWindow *window in application.windows) {
        GPTInspectView(window, responders);
    }

    NSLog(@"[GPTInputDiag] keyboard shown; windows=%lu firstResponders=%lu",
          (unsigned long)application.windows.count, (unsigned long)responders.count);

    for (UIView *responder in responders) {
        id accessory = nil;
        if ([responder respondsToSelector:@selector(inputAccessoryView)]) {
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Warc-performSelector-leaks"
            accessory = [responder performSelector:@selector(inputAccessoryView)];
#pragma clang diagnostic pop
        }

        NSLog(@"[GPTInputDiag] FIRST_RESPONDER classChain=%@ accessory=%@ accessoryChain=%@",
              GPTClassChain(responder),
              accessory ? @"present" : @"nil",
              accessory ? GPTClassChain(accessory) : @"(nil)");

        UIView *ancestor = responder.superview;
        NSUInteger depth = 0;
        while (ancestor && depth < 16) {
            NSLog(@"[GPTInputDiag] ANCESTOR depth=%lu classChain=%@",
                  (unsigned long)depth, GPTClassChain(ancestor));
            ancestor = ancestor.superview;
            depth++;
        }
    }

    if (responders.count == 0) {
        NSLog(@"[GPTInputDiag] no UIView first responder found; no text or draft contents were read");
    }
}

static void GPTKeyboardWillShow(NSNotification *notification) {
    dispatch_async(dispatch_get_main_queue(), ^{
        GPTDumpComposerResponder();
    });
}

__attribute__((constructor))
static void GPTInputDiagnosticsInitialize(void) {
    dispatch_async(dispatch_get_main_queue(), ^{
        [[NSNotificationCenter defaultCenter] addObserverForName:UIKeyboardWillShowNotification
                                                          object:nil
                                                           queue:[NSOperationQueue mainQueue]
                                                      usingBlock:^(__unused NSNotification *note) {
            GPTKeyboardWillShow(note);
        }];
        NSLog(@"[GPTInputDiag] diagnostic module loaded; observing keyboard presentation only");
    });
}
