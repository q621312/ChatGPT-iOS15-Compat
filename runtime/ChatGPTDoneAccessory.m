#import <UIKit/UIKit.h>
#import <objc/runtime.h>

static char GPTDoneToolbarKey;
static char GPTDoneProxyKey;
static IMP GPTOriginalAccessoryGetter = NULL;

@interface GPTDoneActionProxy : NSObject
@property (nonatomic, weak) UIResponder *responder;
- (void)done:(id)sender;
@end

@implementation GPTDoneActionProxy
- (void)done:(__unused id)sender {
    UIResponder *responder = self.responder;
    if (responder && responder.isFirstResponder) {
        [responder resignFirstResponder];
    }
}
@end

static UIToolbar *GPTCreateDoneToolbar(UIResponder *responder) {
    UIToolbar *toolbar = [[UIToolbar alloc] init];
    toolbar.translatesAutoresizingMaskIntoConstraints = NO;
    toolbar.barStyle = UIBarStyleDefault;
    toolbar.translucent = YES;
    if (@available(iOS 13.0, *)) {
        toolbar.backgroundColor = UIColor.systemBackgroundColor;
        toolbar.tintColor = UIColor.labelColor;
    }

    GPTDoneActionProxy *proxy = [GPTDoneActionProxy new];
    proxy.responder = responder;
    UIBarButtonItem *flexible = [[UIBarButtonItem alloc]
        initWithBarButtonSystemItem:UIBarButtonSystemItemFlexibleSpace
        target:nil action:nil];
    UIBarButtonItem *done = [[UIBarButtonItem alloc]
        initWithBarButtonSystemItem:UIBarButtonSystemItemDone
        target:proxy action:@selector(done:)];
    [toolbar setItems:@[flexible, done] animated:NO];
    [toolbar sizeToFit];

    objc_setAssociatedObject(toolbar, &GPTDoneProxyKey, proxy,
                             OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    return toolbar;
}

static UIView *GPTComposerInputAccessory(id self, SEL selector) {
    if (GPTOriginalAccessoryGetter) {
        UIView *existing = ((UIView *(*)(id, SEL))GPTOriginalAccessoryGetter)(self, selector);
        if (existing) return existing;
    }

    UIToolbar *toolbar = objc_getAssociatedObject(self, &GPTDoneToolbarKey);
    if (!toolbar) {
        toolbar = GPTCreateDoneToolbar((UIResponder *)self);
        objc_setAssociatedObject(self, &GPTDoneToolbarKey, toolbar,
                                 OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    }
    return toolbar;
}

static BOOL GPTInstallComposerDoneAccessory(void) {
    Class composerClass = NSClassFromString(@"ChatGPTMessageInputUI.MessageInputUITextView");
    if (!composerClass || ![composerClass isSubclassOfClass: UITextView.class]) {
        NSLog(@"[GPTDone] composer UITextView class unavailable; no global fallback installed");
        return NO;
    }

    SEL selector = @selector(inputAccessoryView);
    Method method = class_getInstanceMethod(composerClass, selector);
    if (!method) {
        NSLog(@"[GPTDone] composer has no inputAccessoryView method");
        return NO;
    }

    const char *types = method_getTypeEncoding(method);
    IMP original = method_getImplementation(method);
    if (class_addMethod(composerClass, selector, (IMP)GPTComposerInputAccessory, types)) {
        GPTOriginalAccessoryGetter = original;
    } else {
        Method ownMethod = class_getInstanceMethod(composerClass, selector);
        GPTOriginalAccessoryGetter = method_setImplementation(ownMethod, (IMP)GPTComposerInputAccessory);
    }

    NSLog(@"[GPTDone] installed scoped Done accessory on %@", NSStringFromClass(composerClass));
    return YES;
}

__attribute__((constructor))
static void GPTDoneAccessoryInitialize(void) {
    @autoreleasepool {
        // All images and Objective-C class metadata are registered before image
        // initializers run. Install only on the exact composer UITextView class.
        GPTInstallComposerDoneAccessory();
    }
}
