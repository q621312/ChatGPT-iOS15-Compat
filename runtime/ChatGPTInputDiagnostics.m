#import <UIKit/UIKit.h>
#import <objc/runtime.h>
#import <stdarg.h>

static NSString *GPTClassChain(id object) {
    if (!object) return @"(nil)";
    NSMutableArray<NSString *> *names = [NSMutableArray array];
    for (Class cls = object_getClass(object); cls; cls = class_getSuperclass(cls)) {
        [names addObject:NSStringFromClass(cls)];
        if (names.count >= 12) break;
    }
    return [names componentsJoinedByString:@" -> "];
}

static void GPTWriteLog(NSString *line) {
    NSString *directory = [NSHomeDirectory() stringByAppendingPathComponent:@"Documents"];
    NSError *error = nil;
    [[NSFileManager defaultManager] createDirectoryAtPath:directory
                              withIntermediateDirectories:YES
                                               attributes:nil
                                                    error:&error];
    if (error) {
        NSLog(@"[GPTInputDiag] cannot create log directory: %@", error.localizedDescription);
        return;
    }
    NSString *path = [directory stringByAppendingPathComponent:@"ChatGPTInputDiagnostics.log"];
    NSString *entry = [NSString stringWithFormat:@"%@ %@\n", [NSDate date], line];
    NSData *data = [entry dataUsingEncoding:NSUTF8StringEncoding];
    NSFileHandle *handle = [NSFileHandle fileHandleForWritingAtPath:path];
    if (handle) {
        @try {
            [handle seekToEndOfFile];
            [handle writeData:data];
            [handle closeFile];
        } @catch (NSException *exception) {
            NSLog(@"[GPTInputDiag] log write exception: %@", exception.name);
            [handle closeFile];
        }
    } else {
        [data writeToFile:path options:NSDataWritingAtomic error:&error];
        if (error) NSLog(@"[GPTInputDiag] cannot write log: %@", error.localizedDescription);
    }
}

static void GPTLog(NSString *format, ...) {
    va_list args;
    va_start(args, format);
    NSString *line = [[NSString alloc] initWithFormat:format arguments:args];
    va_end(args);
    NSLog(@"[GPTInputDiag] %@", line);
    GPTWriteLog(line);
}

static void GPTInspectView(UIView *view, NSMutableArray<UIView *> *responders) {
    if (!view) return;
    if (view.isFirstResponder) [responders addObject:view];
    for (UIView *child in view.subviews) GPTInspectView(child, responders);
}

static void GPTDumpComposerResponder(void) {
    UIApplication *application = UIApplication.sharedApplication;
    NSMutableArray<UIView *> *responders = [NSMutableArray array];
    for (UIWindow *window in application.windows) GPTInspectView(window, responders);

    GPTLog(@"keyboard shown; windows=%lu firstResponders=%lu",
           (unsigned long)application.windows.count, (unsigned long)responders.count);

    for (UIView *responder in responders) {
        id accessory = nil;
        if ([responder respondsToSelector:@selector(inputAccessoryView)]) {
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Warc-performSelector-leaks"
            accessory = [responder performSelector:@selector(inputAccessoryView)];
#pragma clang diagnostic pop
        }
        GPTLog(@"FIRST_RESPONDER classChain=%@ accessory=%@ accessoryChain=%@",
               GPTClassChain(responder), accessory ? @"present" : @"nil",
               accessory ? GPTClassChain(accessory) : @"(nil)");

        UIView *ancestor = responder.superview;
        NSUInteger depth = 0;
        while (ancestor && depth < 16) {
            GPTLog(@"ANCESTOR depth=%lu classChain=%@",
                   (unsigned long)depth, GPTClassChain(ancestor));
            ancestor = ancestor.superview;
            depth++;
        }
    }
    if (responders.count == 0)
        GPTLog(@"no UIView first responder found; no text or draft contents were read");
}

static void GPTKeyboardWillShow(__unused NSNotification *notification) {
    dispatch_async(dispatch_get_main_queue(), ^{ GPTDumpComposerResponder(); });
}

__attribute__((constructor))
static void GPTInputDiagnosticsInitialize(void) {
    dispatch_async(dispatch_get_main_queue(), ^{
        [[NSNotificationCenter defaultCenter] addObserverForName:UIKeyboardWillShowNotification
                                                          object:nil
                                                           queue:[NSOperationQueue mainQueue]
                                                      usingBlock:^(NSNotification *note) {
            GPTKeyboardWillShow(note);
        }];
        GPTLog(@"diagnostic module loaded; file=Documents/ChatGPTInputDiagnostics.log; keyboard presentation only");
    });
}
