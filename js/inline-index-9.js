
        (function () {
          var _pendingModalCalls = [];
          var _omniModalStub = function (key) {
            _pendingModalCalls.push(key);
          };
          // Lightweight stub that queues calls until main.js registers the real function
          if (!window.openFeatureDetailModal) {
            window.openFeatureDetailModal = _omniModalStub;
          }
          // Intercept window.openFeatureDetailModal being set by main.js
          var _realSetterDescriptor = Object.getOwnPropertyDescriptor(window, 'openFeatureDetailModal');
          var _realFn = null;
          Object.defineProperty(window, 'openFeatureDetailModal', {
            configurable: true,
            enumerable: true,
            get: function () { return _realFn || _omniModalStub; },
            set: function (fn) {
              _realFn = fn;
              // Replay any queued calls now that the real function is available
              if (_pendingModalCalls.length > 0) {
                _pendingModalCalls.forEach(function (k) { try { fn(k); } catch (e) { } });
                _pendingModalCalls = [];
              }
            }
          });
        })();
      