import time

Import("env")


def wait_for_test_device(source, target, env):
    print("\n===== [post-upload hook] START: wait for test device =====")
    if "test" in env.GetBuildType():
        print("Waiting 1 second for USB CDC to re-enumerate after test upload...")
        time.sleep(1)
    else:
        print("Not a test upload, nothing to wait for.")
    print("===== [post-upload hook] END =====\n")


env.AddPostAction("upload", env.VerboseAction(wait_for_test_device, "Running post-upload hook"))
