import time

Import("env")


def wait_for_test_device(source, target, env):
    if "test" in env.GetBuildType():
        print("Waiting 1 second for USB CDC to re-enumerate after test upload...")
        time.sleep(1)


env.AddPostAction("upload", wait_for_test_device)
