import struct

with open('tools/AndroidManifest_clean.xml', 'rb') as f:
    raw = bytearray(f.read())

# Check string 55
string_count, style_count, flags, strings_start, styles_start = struct.unpack('<IIIII', raw[16:36])
offsets = list(struct.unpack(f'<{string_count}I', raw[36:36 + string_count * 4]))

strings_base = 8 + strings_start
p55 = strings_base + offsets[55]
l55 = struct.unpack('<H', raw[p55:p55+2])[0]
str55 = raw[p55+2:p55+2+l55*2].decode('utf-16le')
print(f'Original String 55: "{str55}" (len={l55})')

target_str = "android.permission.CAMERA"
new_bytes = struct.pack('<H', len(target_str)) + target_str.encode('utf-16le') + b'\x00\x00'
old_bytes_len = 2 + l55 * 2 + 2 # length + utf16 chars + null terminator
print('Old bytes length:', old_bytes_len, 'New bytes length:', len(new_bytes))

# If lengths differ:
diff = old_bytes_len - len(new_bytes)
print('Length difference:', diff)

# Can we pad new_bytes to be the EXACT same length as old_bytes so NO offsets need to change?
# In UTF-16 StringPool, string is null-terminated. Extra null bytes at the end of the string are harmless padding!
# But wait, does AXML string pool require exact length prefix?
# Length prefix is len(target_str) = 25 (0x19 0x00).
# If we replace old_bytes with new_bytes + diff zero bytes:
padded_new_bytes = new_bytes + b'\x00' * diff
print('Padded new bytes length:', len(padded_new_bytes))
raw[p55:p55+old_bytes_len] = padded_new_bytes

with open('tools/AndroidManifest_patched.xml', 'wb') as f:
    f.write(raw)

from androguard.core.apk import APK
apk_test = APK('tools/AndroidManifest_patched.xml', raw=True)
print('Patched APK permissions:', apk_test.get_permissions())
